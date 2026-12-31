import type { CallStatus, Run } from '../../lib/api'

export const agentNames: Record<string, string> = {
  material_intelligence: 'Material agent',
  knowledge_mapping: 'Knowledge agent',
  learning_strategy: 'Strategy agent',
  assessment: 'Assessment agent',
  performance_intelligence: 'Performance agent',
  verification: 'Verification agent',
}

export const toolNames: Record<string, string> = {
  get_course_materials: 'Looked at your documents',
  search_academic_sources: 'Searched your documents',
  get_course_syllabus: 'Read the topic map',
  get_student_performance: 'Read your results',
  predict_topic_mastery: 'Updated the estimates',
  generate_assessment: 'Prepare a test',
  evaluate_student_answer: 'Mark an answer',
  record_assessment_result: 'Save the marks',
  create_study_plan: 'Make a study plan',
  update_study_plan: 'Update the study plan',
  schedule_revision: 'Plan revision',
  verify_task_completion: 'Check finished tasks',
  generate_readiness_report: 'Calculate your readiness',
}

export const callNames: Record<CallStatus, string> = {
  running: 'Not finished',
  done: 'Done',
  failed: 'Failed',
  refused: 'Not allowed',
  declined: 'You said no',
}

export const runNames: Record<Run['status'], string> = {
  queued: 'Waiting to start',
  running: 'Working',
  waiting_approval: 'Needs your approval',
  waiting_student: 'Has a question for you',
  finished: 'Finished',
  stopped: 'Stopped at a limit',
  failed: 'Could not finish',
  cancelled: 'Cancelled',
}
