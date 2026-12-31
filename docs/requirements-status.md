# Requirements status

A requirement is verified only when its test passes. Every requirement not listed here is not started. IDs match the approved design.

| ID | Requirement | Status | Evidence |
| --- | --- | --- | --- |
| FR-01 | Register and log in | Verified | `test_auth.py`, `foundation.spec.ts` |
| FR-02 | Manage academic profile | Verified | `test_profile_changes_survive_a_new_login` |
| FR-03 | Create semesters and courses | Verified | `test_academics.py`, `foundation.spec.ts` |
| FR-04 | Exam date, target grade, exam format | Partial | Saved and checked. The planner that uses them comes in Phase 6. |
| FR-06 | Access only own resources | Verified for current tables | `test_isolation.py`. Sharing is advanced scope. |
| FR-07 | Separate workspace per course | Verified | `test_search_by_meaning_by_words_and_inside_one_course` |
| FR-08 to FR-25 | Upload, library, reading, OCR, passages, sources and correction | Verified, except handwriting and formulas below | `test_file_checks.py`, `test_materials.py`, `materials.spec.ts` |
| FR-26, 27, 29, 32 | Topics, concepts, learning order and conflicts | Partial | `test_topics.py` checks everything the code does with the answers. The quality of the answers has not been measured, because no API key is set. The target is F1 0.80 against hand-made lists for 3 courses. |
| FR-28, 30, 31, 33 | Sources, several files per topic, gaps, map and list | Verified with scripted AI answers | `test_topics.py`, `topics.spec.ts` |
| Handwriting | Read handwritten pages | Partial | Consent, limits, checking and correction are tested with a stand-in for Gemini. Real handwriting has not been tried, because no API key is set. |
| Formulas | Recognise mathematics | Partial | Only the handwriting reader is asked for formulas. Formulas in printed files are kept as plain characters and may lose their layout. |
| NFR-01 | Secure authentication | Verified for current endpoints | `test_every_private_endpoint_needs_a_login` |
| NFR-07 | Responsive interface | Partial | Browser tests run at 360 px. No accessibility audit yet. |
| NFR-10 | Rate and cost limits | Partial | Login, registration, upload size, handwriting pages and AI requests per day are limited. |
| NFR-13 | Automated tests | Partial | Grows with each phase |
| NFR-15 | No leaks between students | Verified for current tables | `test_isolation.py` |

## Differences from the approved design

| Design | Built | Why |
| --- | --- | --- |
| paddleocr and sentence-transformers packages | The same model families through ONNX Runtime | A much smaller install that runs without a graphics card |
| Approximate vector index (HNSW) | Exact comparison within one course | A course is small enough, and no result is missed |
| Paid Gemini model | Gemini 3.5 Flash-Lite, which has a free tier. Not yet tried with a real key. | The project has no budget. Students are told that Google may use what they send. |
| Live progress over a stream | The page asks every 2 seconds while a file is being read | Simpler. Streaming comes with the agent in Phase 6. |

## Known limits

- Course material is expected to be in English. The search model and word search are English only.
- Tables without drawn lines are read as plain text.
- Pictures and diagrams on a page with text are counted, but not described.
- Virus scanning was checked by hand against a real ClamAV with a test signature. The automatic tests use a stand-in for its network protocol.
