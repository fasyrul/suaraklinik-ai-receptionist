# DermKlinik RAG guide

Prototype 0.5.0 · 29 October 2026 · fictional development data

## What is connected?

The accepted DermKlinik scenario supplies 50 development FAQs. Forty-seven administrative records are searched through local multilingual E5 embeddings and Chroma. Three safety-related entries correspond to fixed runtime policies. Medical advice and recognised emergencies bypass answer generation.

## Question to answer

1. Type a question, or record speech with local Whisper and review its transcription before sending.
2. Safety rules check for medical or emergency requests. FAQ relevance rules identify supported administrative subjects. Unsupported subjects cannot use arbitrary retrieved passages as answers.
3. E5 converts the question into a search vector. Chroma retrieves up to three eligible passages. Similarity alone does not establish that a passage answers the question.
4. If a model is selected, Qwen receives compact retrieved passages and approved candidate answer IDs. It selects IDs rather than freely writing clinic facts.
5. The app validates the selected IDs and topic coverage, then displays approved wording. An invalid model response can use a supported source fallback. Missing evidence and system errors are labelled separately.
6. Lihat asas jawapan and CSV exports preserve the sources, selected IDs, versions, timings and whether a model attempt occurred.

An insurer not in the approved fictional list remains unconfirmed. It must not become a yes/no claim from model knowledge. A static FAQ cannot confirm a live appointment; use the preview-and-confirm appointment form.

## Edit the knowledge

Read DERMKLINIK_EDIT_GUIDE.html. clinic_data.json is the master. Save edits, increase the version and rebuild through the interface. The generated knowledge/DermKlinik_FAQ_50_Active.txt is a readable export. A changed source makes the old index stale and unusable until rebuilt.

## Configuration and report wording

Embedding model: intfloat/multilingual-e5-small, pinned local ONNX CPU runtime, 384-dimensional normalised vectors with query:/passage: prefixes. Chroma stores vectors locally. Configured maximum chunk size is 200 tokens with 30-token overlap; actual chunks are recorded in the manifest. Retrieval uses top 3 with a 0.70 minimum similarity. These are development settings, not an independently optimised threshold.

Qwen3-1.7B runs through the LM Studio localhost API. The connector requests structured output, temperature 0.2 and at most 256 output tokens, with /no_think. Verify reasoning Off in LM Studio; a prompt does not independently verify the server setting. The installed Q8_0 model and custom browser interface differ from the proposal's planned Q4_K_M and Streamlit. Restricted approved-answer selection is an implementation refinement that should be stated in the report.

Forty-seven canonical development questions are integration checks, not unseen accuracy results. Optional routing classification is separate from RAG answer selection. The original pilot still uses 11 intent labels; proposal 12-class alignment, wider language/safety evaluation, guided voice appointment dialogue and final held-out/user evaluation remain unfinished. Fallback success must not be reported as successful Qwen generation.

## Voice and appointments

Whisper transcription runs locally and must be checked before submission. Dengar jawapan uses online Microsoft Edge TTS only when requested. Voice errors and speech latency require separate evaluation. See VOICE_GUIDE.html.

DermKlinik slots follow the two fictional doctors' rosters, clinic hours, lunch and the bounded closure calendar. Booking, changing and cancelling require a preview and explicit confirmation. No real payments, calls, transfers or clinic contact occur.
