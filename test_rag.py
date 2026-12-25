import json
import csv
import io
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
import rag
from engine import respond
from app import export_csv

class RagTests(unittest.TestCase):
    def setUp(self):
        legacy=json.loads((Path(__file__).parent/'test_fixtures/legacy_clinic.json').read_text())
        original=rag.read_json
        def read(file):
            return legacy if Path(file).name=='clinic_data.json' else original(file)
        for p in (patch('rag.read_json',side_effect=read),patch('engine.read_data',return_value=(legacy,'legacy-fixture'))):
            p.start();self.addCleanup(p.stop)
    def fixtures(self):
        config=rag.config()
        records=rag.source_records()
        manifest={'version':'test-knowledge','fingerprint':'fresh','records':records,'config':config,
            'embedding_model':'intfloat/multilingual-e5-small','embedding_revision':'test',
            'clinic_snapshot':rag.read_json(rag.ROOT/'clinic_data.json')}
        evidence=[{'source_id':r['id'],'chunk_id':r['id']+'-001','topic':r['topic'],'similarity':.9,
            'text':r['content'],'title':r['title'],'information_status':r['information_status'],
            'source_file':r['source'],'source_revision':r['source_revision']} for r in records]
        return evidence,manifest
    def run_answer(self,question,intents,selected=None,model='qwen'):
        e,m=self.fixtures()
        with patch('rag.retrieve',return_value=(e,m)),patch('rag.fingerprint',return_value='fresh'),patch('rag.generate_selection',return_value=selected or []):
            return rag.answer(question,intents,model)
    def test_safety_and_booking_bypass_rag(self):
        for question,method in [('Krim apa sesuai untuk ruam?','safety_fixed'),('Saya sesak nafas','safety_fixed'),('Book appointment esok','sqlite_form')]:
            with patch('rag.answer') as retrieval:
                result=respond(question,model='qwen',answer_mode='rag')
                retrieval.assert_not_called()
                self.assertEqual(result['answer_method'],method)
                self.assertEqual(result['retrieved'],[])
    def test_rag_failure_is_explicit(self):
        with patch('rag.answer',side_effect=rag.RagError('Sumber telah berubah')):
            result=respond('Klinik dekat mana?',answer_mode='rag')
        self.assertEqual(result['answer_method'],'rag_unavailable')
        self.assertEqual(result['source'],[])
    def test_unknown_panel_remains_unknown(self):
        result=self.run_answer('Panel Prudential?', ['insurance'],['CK-PANELS'])
        self.assertIn('belum tersedia',result['answer'])
        self.assertNotIn('Ya,',result['answer']);self.assertNotIn('Tidak,',result['answer'])
        self.assertEqual(result['selected_source_ids'],['CK-PANELS'])
    def test_sunday_answer_uses_snapshot_and_source(self):
        result=self.run_answer('Ahad boleh datang pukul 10?', ['hours'],['CK-HOURS'])
        self.assertEqual(result['answer'],'Klinik tutup pada Ahad.')
    def test_no_model_uses_only_known_topic_sources(self):
        result=self.run_answer('Klinik dekat mana?', ['location'],model='')
        self.assertEqual(result['answer_method'],'rag_source_fallback')
        self.assertIn('Shah Alam',result['answer'])
        self.assertFalse(result['generation_attempted'])
        result=self.run_answer('Random unrelated question',['unknown'],model='')
        self.assertEqual(result['answer_method'],'rag_missing')
        self.assertEqual(result['source'],[])
    def test_invalid_model_source_and_incomplete_output_rejected(self):
        candidates=[{'answer_id':'CK-PRICE','answer':'Unknown','topic':'price'}]
        for content,finish in [({'answer_ids':['NOT-RETRIEVED']},'stop'),({'answer_ids':['CK-PRICE','CK-PRICE']},'stop'),({'answer_ids':['CK-PRICE'],'answer':'RM50'},'stop'),({'answer_ids':['CK-PRICE']},'length'),({'answer_ids':'CK-PRICE'},'stop')]:
            with self.subTest(content=content,finish=finish),patch('engine.lm_request',return_value={'choices':[{'finish_reason':finish,'message':{'content':json.dumps(content)}}]}),self.assertRaises(rag.RagError):
                rag.generate_selection('Question',candidates,[],'qwen',rag.config())
    def test_model_failure_does_not_invent_answer(self):
        e,m=self.fixtures()
        with patch('rag.retrieve',return_value=(e,m)),patch('rag.fingerprint',return_value='fresh'),patch('rag.generate_selection',side_effect=TimeoutError):
            result=rag.answer('Berapa bayaran konsultasi?',['price'],'qwen')
        self.assertEqual(result['answer_method'],'rag_source_fallback')
        self.assertIn('belum tersedia',result['answer'])
        self.assertTrue(result['generation_attempted'])
    def test_no_evidence_no_answer_or_model_call(self):
        _,m=self.fixtures()
        with patch('rag.retrieve',return_value=([],m)),patch('rag.generate_selection') as generator:
            result=rag.answer('Question',['unknown'],'qwen')
            generator.assert_not_called()
            self.assertEqual(result['answer_method'],'rag_missing')
    def test_partial_multiple_topic_selection_uses_complete_sources(self):
        result=self.run_answer('Harga dan panel?', ['price','insurance'],['CK-PRICE'])
        self.assertEqual(result['answer_method'],'rag_source_fallback')
        self.assertEqual(set(result['selected_source_ids']),{'CK-PRICE','CK-PANELS'})
    def test_missing_one_topic_does_not_present_partial_as_complete(self):
        e,m=self.fixtures();e=[x for x in e if x['topic']=='price']
        with patch('rag.retrieve',return_value=(e,m)),patch('rag.fingerprint',return_value='fresh'),patch('rag.generate_selection',return_value=['CK-PRICE']):
            result=rag.answer('Harga dan panel?', ['price','insurance'],'qwen')
        self.assertEqual(result['answer_method'],'rag_missing');self.assertEqual(result['source'],[])
    def test_conflicting_topic_sources_require_review(self):
        e,m=self.fixtures();r={**m['records'][0],'id':'FAQ-HOURS'};m['records'].append(r);e.append({**e[0],'source_id':'FAQ-HOURS'})
        with self.assertRaises(rag.RagError):rag.approved_candidates('Buka?', ['hours'],e,m)
    def test_changed_source_during_generation_rejected(self):
        e,m=self.fixtures()
        with patch('rag.retrieve',return_value=(e,m)),patch('rag.fingerprint',return_value='changed'),patch('rag.generate_selection',return_value=['CK-LOCATION']),self.assertRaises(rag.RagError):
            rag.answer('Klinik dekat mana?', ['location'],'qwen')
    def test_stale_index_rejected_before_search(self):
        with patch('rag.status',return_value={'ready':False,'message':'Bina semula indeks'}),patch('rag.embedder') as enc,self.assertRaises(rag.RagError):
            rag.retrieve('Question');enc.assert_not_called()
    def test_oversized_source_is_not_silently_truncated(self):
        class Encoder:
            def token_count(self,_):return 201
        record={'id':'FAQ-LONG','title':'Long','content':'text'}
        with self.assertRaises(rag.RagError):rag.split_record(record,Encoder(),rag.config())
    def test_unapproved_extra_faq_excluded(self):
        original=rag.read_json
        def read(file):
            if Path(file).name=='extra_faqs.json':return {'records':[{'id':'FAQ-NO','approved':False}]}
            return original(file)
        with patch('rag.read_json',side_effect=read):self.assertNotIn('FAQ-NO',[r['id'] for r in rag.source_records()])
    def test_export_contains_exact_retrieval_evidence(self):
        e,_=self.fixtures();content=export_csv([{'question':'Panel?','retrieved':e[:1],'answer_mode':'rag','answer_method':'rag_grounded'}])
        row=list(csv.DictReader(io.StringIO(content.decode('utf-8-sig'))))[0]
        self.assertEqual(json.loads(row['retrieved_json']),e[:1]);self.assertEqual(row['answer_mode'],'rag')
        self.assertEqual(row['facts_correct'],'')

    def test_unrelated_valid_source_selection_is_blocked(self):
        e,m=self.fixtures()
        with patch('rag.retrieve',return_value=(e,m)),patch('rag.generate_selection',return_value=['CK-LOCATION']) as generator:
            result=rag.answer('Klinik ada wifi?',['unknown'],'qwen')
        generator.assert_not_called()
        self.assertEqual(result['answer_method'],'rag_missing')
        self.assertEqual(result['selected_source_ids'],[])
        self.assertNotIn('Shah Alam',result['answer'])

    def test_faq_subject_gate_keeps_original_router_label(self):
        from engine import rule_intents,normalize
        question='Kos nak jumpa doktor berapa?'
        self.assertEqual(rule_intents(normalize(question)),['unknown'])
        result=self.run_answer(question,['unknown'],['CK-PRICE'])
        self.assertEqual(result['rag_topics'],['price'])
        self.assertIn('Maklumat harga konsultasi belum tersedia',result['answer'])
        self.assertEqual(result['selected_source_ids'],['CK-PRICE'])

    def test_extra_faq_explicitly_replaces_matching_original(self):
        original=rag.read_json
        replacement={'id':'FAQ-CONTACT','replaces':'CK-CONTACT','topic':'contact','title':'Hubungan rekaan','answer':'Maklumat hubungan rekaan masih belum tersedia.','source':'knowledge/extra_faqs.json','information_status':'unavailable','fictional':True,'approved':True}
        def read(file):
            if Path(file).name=='extra_faqs.json':return {'version':'test-extra','records':[replacement]}
            return original(file)
        with patch('rag.read_json',side_effect=read):
            records=rag.source_records()
        self.assertIn('FAQ-CONTACT',[r['id'] for r in records])
        self.assertNotIn('CK-CONTACT',[r['id'] for r in records])
        replacement['topic']='price'
        with patch('rag.read_json',side_effect=read),self.assertRaises(rag.RagError):rag.source_records()

if __name__=='__main__':unittest.main(verbosity=2)
