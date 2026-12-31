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
| FR-34, 36, 37, 40, 41 | Questions, citations, depth, follow-ups, general knowledge apart | Verified with scripted AI answers | `test_assistant.py`, `assessment.spec.ts`. A paragraph is shown as "from your documents" only if its quote is really in the passage. |
| FR-35 | Use uploaded material first | Verified | `test_search_quality.py`: the right passage was in the first 5 for 46 of 50 questions (92%, target 85%). The passages and questions were written for this project, so real lectures may do worse. |
| FR-38, 39, 42 | Examples, comparisons, declining | Partial | The rules and their display are tested. Whether Gemini declines 20 unanswerable questions has not been measured, because no API key is set. |
| FR-43, 45, 46, 48, 50, 51, 52, 53 | Questions from topics, settings, marks by key, feedback, results by topic, adapting level, timed exams, report | Verified with scripted AI answers | `test_assessments.py`, `assessment.spec.ts` |
| FR-44 | Question formats | Partial | Seven of eight are answered and marked. The spoken viva is advanced scope and not started. |
| FR-47 | Mark written answers by rubric | Partial | Works, is labelled an estimate, needs the student's own words for every mark, and can be challenged once. Agreement with human marks on 100 answers has not been measured. |
| FR-49 | Name misconceptions | Verified with scripted AI answers | Each wrong option carries the mistake behind it. In written answers a misconception needs the words that show it. |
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
| Assistant answers stream in word by word | The answer appears when it is complete | Its quotes must be checked before anything is shown as coming from the documents. |
| `assessment_results` table | Totals are added up from the answers when they are read | Topic totals always equal the sum of their questions, also after a mark is changed. |
| Every question format in a quiz | A quiz has the three formats with a key. Written answers are in exams. | A quiz marks at once. Marking each written answer by itself would use up the free AI limit. |

## Known limits

- A question's key comes from the AI. The code checks its form and its source, but cannot check that the marked option is really right. Only an estimated mark can be challenged so far.
- The minutes for each question format are our own estimate, set in `services/assessments.py`.
- Course material is expected to be in English. The search model and word search are English only.
- Tables without drawn lines are read as plain text.
- Pictures and diagrams on a page with text are counted, but not described.
- Virus scanning was checked by hand against a real ClamAV with a test signature. The automatic tests use a stand-in for its network protocol.
