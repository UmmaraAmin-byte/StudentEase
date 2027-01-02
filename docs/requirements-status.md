# Requirements status

A requirement is verified only when its test passes. "Verified with scripted AI answers" means the code was tested with prepared answers in place of Gemini. IDs match the approved design.

| ID | Requirement | Status | Evidence |
| --- | --- | --- | --- |
| FR-01 | Register and log in | Verified | `test_auth.py`, `foundation.spec.ts` |
| FR-02 | Manage academic profile | Verified | `test_profile_changes_survive_a_new_login` |
| FR-03 | Create semesters and courses | Verified | `test_academics.py`, `foundation.spec.ts` |
| FR-04 | Exam date, target grade, exam format | Verified | Date and target drive the plan (`test_planning.py`). The format is shown and does not change the plan. |
| FR-05 | View preparation history | Verified | `test_account.py`, the History page in `assessment.spec.ts` |
| FR-06 | Access only own resources | Verified | `test_isolation.py`. Sharing is advanced scope. |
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
| FR-54, 62, 63 | Assess, explain, approve or change the plan | Verified with scripted AI answers | `test_agents.py`, `plan.spec.ts`. The evidence of a task is written by code from stored results. |
| FR-55, 56, 57, 61 | Free time, priorities, personal plan, revision days | Verified | `test_planning.py`, `test_two_courses_share_the_day` |
| FR-58 | Update the plan after assessments | Verified with scripted AI answers | `test_a_failed_test_changes_the_next_tasks` |
| FR-59, 60 | Find and move missed tasks | Verified | `test_plans.py` |
| FR-64 to 72 | Readiness, strong and weak topics, tests, next tasks, score over time, its parts and its range | Verified | `test_the_parts_of_the_score_add_up`, `test_readiness_by_hand`, `assessment.spec.ts`. The score is an estimate of knowledge. How well it predicts real exam grades is unknown. |
| Marks and grades | Marking scheme with a lab, what each grade needs in the final, GPA, CGPA, own scale for other universities | Verified | `grades.test.ts`, `estimates.test.ts`, `test_marks.py`, `marks.spec.ts`. The scale and the weights follow the COMSATS notifications of December 2020 and November 2021. That quizzes count 15% and assignments 10% comes from course handbooks, because the notification only gives 25% for both. |
| Practice papers | Class quiz, assignment, midterm, final, and the lab versions with a project | Verified with scripted AI answers | `test_marks.py`, `marks.spec.ts`. The teacher's own papers are sent as a model of style. How close Gemini comes to that style has not been measured. Numbers of questions and minutes are our own choice. |
| AR-01, 03 to 13 | Allowed tools, state, recovery, checks, reasons, log, approval, pause, limits | Verified with scripted AI answers | `test_agents.py`: each of the 13 tools fails once and recovers, a killed worker continues without repeating a step, an endless loop is stopped |
| AR-02 | Choose the right tools for a goal | Partial | 40 situations with expected tools are ready in `backend/evaluation/agents.py`. They have not been run, because no API key is set. |
| Handwriting | Read handwritten pages | Partial | Consent, limits, checking and correction are tested with a stand-in for Gemini. Real handwriting has not been tried, because no API key is set. |
| Formulas | Recognise mathematics | Partial | Only the handwriting reader is asked for formulas. Formulas in printed files are kept as plain characters and may lose their layout. |
| Sample students | 500 invented students for a demonstration, labelled, apart from real ones, and removable with one command | Verified | `test_samples.py`, `demo.spec.ts`. Names, marks and answers are invented. They prove nothing about how well the app helps real students. |
| Assignments | Draft from own documents in the student's own Word template | Verified with scripted AI answers | `test_assignments.py`, `assignments.spec.ts`. The quality of the drafts of Gemini has not been measured. |
| ML-01 | Train and compare three models | Verified | [Report](../ml/reports/mastery-v2.md), written by one command. On 1,785 unseen students XGBoost reached ROC-AUC 0.776 and Brier 0.140, against 0.164 for the average of the topic. On 1,261 university students, whom it never saw in any form, it reached only 0.649 and was about 9 points too hopeful. |
| ML-02 | Split without leaks | Verified | `ml/tests/test_training.py`. A test on later dates with unseen students gave ROC-AUC 0.785. |
| ML-03 | Versioned, reproducible model | Verified | `ml/tests/test_model.py`: a reloaded model predicts the same, and a changed file is refused |
| ML-04 | Prediction affects the next study activity | Verified | `test_planning.py`: a lower estimate raises the priority |
| ML-06 | Learn from the app's own students, with permission | Verified, not yet with enough real students of the app | `test_training.py`, `ml/tests/test_learning.py`, `model.spec.ts`. With real students of a university course, a class of 30 raised ROC-AUC for 400 others from 0.649 to 0.684 ([report](../ml/reports/learning.md)). |
| ML-07 | Predict the final exam from earlier marks | Verified on public data | [Report](../ml/reports/exam-v1.md): 12.3 points off on average for 889 unseen students, against 17.8 for their average so far. 13 to 16 points off on a course it had not seen. Not tested on a Pakistani university. |
| ML-05 | Classify question difficulty | Partial | Classifiers beat the most common level on public exam questions (71% against 33%, [report](../ml/reports/difficulty.md)). No course questions have been labelled by hand yet, so the app does not use them. |
| NFR-01 | Secure authentication | Verified | `test_every_private_endpoint_needs_a_login` |
| NFR-02 | Private storage | Verified | `test_file_links_expire_and_cannot_be_forged` |
| NFR-03 | Background processing | Verified on one machine | Files are read in the background. With 20 students uploading 5 MB each at the same moment, every upload was answered within 1 second (4 processors, 1 January 2027). Topic maps, tests and agents have their own queue (`test_reading_files_does_not_hold_up_other_jobs`): with four scans, a long PDF and slides in line, a topic map started after 0.6 s instead of 130 s. |
| NFR-04 | Reliable status and recovery | Verified | `test_a_temporary_failure_is_tried_again`, `test_a_file_does_not_hang_when_the_worker_dies`, `test_a_job_that_was_cut_off_starts_again`, `test_a_crowd_does_not_block_the_server` |
| NFR-05 | Citations | Verified with scripted AI answers | A paragraph whose quote is not in its passage is never shown as coming from the documents (`test_assistant.py`) |
| NFR-06 | Separate, fast prediction service | Verified on one machine | `test_the_service_is_fast_enough`: 95% of predictions for 500 answers and 40 topics within 200 ms |
| NFR-07 | Responsive, accessible interface | Verified by automatic checks | The browser tests open every page at 7 widths from 320 to 1920 px and check the main pages with axe for WCAG 2.2 AA. No person has tested it with a screen reader. |
| NFR-08 | Agent logs | Verified | `test_every_step_has_a_reason_and_a_row` |
| NFR-09 | Protection from orders inside documents | Verified for the rules in the code | `test_attacks.py`: 30 attack texts, and an AI that obeys them, change nothing |
| NFR-10 | Rate and cost limits | Verified | Login, registration, export, upload size, handwriting pages, tokens of an agent run, and AI requests per day, which are counted before each request. |
| NFR-11 | Data deletion and export | Verified | `test_account.py`, `account.spec.ts`. Every table with an owner is checked. `infra/backup.sh` deletes backups after 14 days. |
| NFR-12 | Every prediction names its model | Verified | `test_every_prediction_names_its_model` |
| NFR-13 | Automated tests | Verified | [Test report](testing.md). The checks on GitHub fail below 80% line coverage of the backend. The browser tests cover the main journeys. |
| NFR-14 | Backup and recovery | Verified in Docker | `infra/restore-test.sh` runs on every push: it saves, deletes everything, restores and compares. `infra/server.sh` schedules the daily backup, and the admin page warns if it is late. |
| NFR-15 | No leaks between students | Verified | `test_isolation.py` |

## Added for a public launch

| Part | Status | Evidence |
| --- | --- | --- |
| Confirm an email address, replace a forgotten password | Verified with a stand-in for the mail server | `test_launch.py`, `launch.spec.ts`. The whole way, from the button to the new password, was also done by hand in a browser on the Streamlit setup, with a local mail server that asks for TLS and a login. Not yet sent through Gmail. |
| Terms of use, privacy notice, 18 or older | Built | `launch.spec.ts`. **No lawyer has read the texts.** |
| Free trial, passes, Safepay payments | Verified with a stand-in for Safepay | `test_launch.py`: a payment counts once, a false message opens nothing, a lost message is found later. It follows Safepay's own library, but has not been tried with a Safepay account. |
| Fair sharing of the AI limit | Verified | `test_launch.py` |
| Admin page, warnings by email | Verified | `test_launch.py`, `launch.spec.ts` |
| Server with HTTPS, daily backups, updates | Verified in Docker on an Arm processor | The `server` job on GitHub runs `infra/server.sh install` on every push. A real domain has not been tried. |
| Android app | Verified on emulators | `app.spec.ts` in `frontend/e2e-android` runs a student's journey on Android 14 and 15 against the Docker setup: connect, sign up, upload, open, print, export, sign-in kept, server lost and found. On Android 8 it installs and says what to update. It has not been tried on a real phone. |

Not built, because the design lists them as advanced scope: the spoken viva, and sharing with other students.

## Measurements that need a Gemini key

These parts work with prepared answers, but nobody has measured how good the real AI is at them:

1. Topics and concepts against topics listed by hand (target F1 0.80)
2. 20 questions that the documents do not answer
3. Marks of 100 written answers against a person
4. 40 situations for the agents: `uv run python -m evaluation.agents` in `backend`
5. Handwriting and formulas

## Differences from the approved design

| Design | Built | Why |
| --- | --- | --- |
| paddleocr and sentence-transformers packages | The same model families through ONNX Runtime | A much smaller install that runs without a graphics card |
| Approximate vector index (HNSW) | Exact comparison within one course | A course is small enough, and no result is missed |
| Paid Gemini model | Gemini 3.5 Flash-Lite, which has a free tier. Not yet tried with a real key. | The project has no budget. Students are told that Google may use what they send. |
| Live progress over a stream | The page asks every 2 seconds while a file is being read | Simpler, and it works for the steps of the agents too. |
| Assistant answers stream in word by word | The answer appears when it is complete | Its quotes must be checked before anything is shown as coming from the documents. |
| `assessment_results` table | Totals are added up from the answers when they are read | Topic totals always equal the sum of their questions, also after a mark is changed. |
| Every question format in a quiz | A quiz has the three formats with a key. Written answers are in exams. | A quiz marks at once. Marking each written answer by itself would use up the free AI limit. |
| ASSISTments for training | XES3G5M for training and a university course (DBE-KT22) as a second test | The ASSISTments host could not be reached and its terms forbid copies. XES3G5M allows commercial use, which the app needs because students will pay. |
| Response time as an input of the model | Kept in the code, not used by the model | XES3G5M has no response times. The training on answers from this app uses it. |
| Random Forest and XGBoost without limits | Both must follow one rule: more right answers never lower a prediction | Otherwise a right answer could lower a student's estimate. It costs 0.0002 of the Brier score for XGBoost. |
| `is_active` in `model_versions` | The file `ml/models/active` names the active model | The service that loads the model also decides which one it is. |
| `revision_schedules` table | Revision days are tasks of the plan with their interval | One place for everything that is due |
| Cost of each agent run | Tokens are counted and limited | The free tier has no price |

## Known limits

- How well Gemini leads the agents has not been measured. A wrong choice wastes a step, but cannot break a rule.
- The prediction model learned from school mathematics. On one university course its estimates were about 9 points too high on average, and it ordered students less well. The Progress page says so. It now trains on answers of this app's students by itself once 20 of them allow it.
- Overall ability and question level decide most of a prediction. Two topics of one student look alike until each has several answers.
- A question's key comes from the AI. The code checks its form and its source, but cannot check that the marked option is really right. Only an estimated mark can be challenged so far.
- The minutes for each question format are our own estimate, set in `services/assessments.py`.
- Course material is expected to be in English. The search model and word search are English only.
- Tables without drawn lines are read as plain text.
- Pictures and diagrams on a page with text are counted, but not described.
- Virus scanning was checked by hand against a real ClamAV with a test signature. The automatic tests use a stand-in for its network protocol.
