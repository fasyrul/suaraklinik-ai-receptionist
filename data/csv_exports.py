"""Encode development CSVs and save appointment audit exports."""

import csv
from datetime import datetime, timezone
import io
import json
import uuid

COLUMNS = ['test_id','timestamp','question','answer','intents','route','mode','model','seconds','total_seconds','source','note','app_version','data_version','data_hash','answer_mode','answer_method','routing_model','rag_topics','knowledge_version','knowledge_hash','embedding_model','embedding_revision','rag_config_version','generator_policy','retrieval_seconds','generation_seconds','generation_attempted','selected_source_ids','retrieved_json','facts_correct','language_appropriate','instructions_followed','reviewer_notes']

COLUMNS += ['input_method','stt_id','stt_model','stt_revision','stt_language','stt_compute_type','stt_policy','audio_seconds','stt_seconds','stt_request_seconds','raw_transcript','reviewed_transcript','transcript_edited','transcript_reviewed','stt_reference_text','stt_reviewer_notes','tts_status','tts_voice','tts_seconds']
COLUMNS += ['stt_provider','stt_transport','stt_session_id','stt_finalize_seconds','stt_timing_basis']
COLUMNS += ['tts_package_version','tts_error_code','tts_provider_status','tts_error_message']
COLUMNS += ['proposal_intent','proposal_intent_route']

def export_csv(records):
    if not isinstance(records, list) or not 1 <= len(records) <= 1000 or any(not isinstance(r, dict) for r in records):
        raise ValueError('Invalid records')
    out = io.StringIO(newline='')
    writer = csv.writer(out)
    writer.writerow(COLUMNS)
    for record in records:
        row = []
        for column in COLUMNS:
            value = json.dumps(record.get('retrieved',[]),ensure_ascii=False) if column=='retrieved_json' else record.get(column, '')
            value = '; '.join(map(str, value)) if isinstance(value, list) else str(value)
            if value.lstrip().startswith(('=', '+', '-', '@')):
                value = "'" + value
            row.append(value)
        writer.writerow(row)
    return ('\ufeff' + out.getvalue()).encode('utf-8')


def save_appointment_log(rows, folder):
    fields = ['event_id','timestamp','operation','outcome','appointment_id','before_json','after_json','message']
    buffer = io.StringIO(newline='')
    writer = csv.DictWriter(buffer,fieldnames=fields)
    writer.writeheader()
    writer.writerows(rows)
    folder.mkdir(exist_ok=True)
    name = 'FYP_Appointment_Log_'+datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%S')+'_'+uuid.uuid4().hex[:8]+'.csv'
    (folder/name).write_text(buffer.getvalue(),encoding='utf-8-sig',newline='')
    return name
