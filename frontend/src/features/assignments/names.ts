/** What a line of the cover can hold. */
export const factNames: Record<string, string> = {
  name: 'Your name',
  reg_no: 'Registration number',
  section: 'Section or class',
  semester: 'Semester',
  programme: 'Programme',
  department: 'Department',
  university: 'University',
  course: 'Course',
  course_code: 'Course code',
  teacher: 'Teacher',
  title: 'Title of the assignment',
  number: 'Assignment number',
  date: 'Date',
}

/** The same in every assignment, so the student types them once. */
export const lasting = ['name', 'reg_no', 'section', 'semester', 'programme', 'department', 'university']

export const QUESTIONS = '*'

/** "3 days left", "Due today" or "2 days late". */
export function due(days: number): string {
  if (days < 0) return days === -1 ? '1 day late' : `${-days} days late`
  if (days === 0) return 'Due today'
  return days === 1 ? 'Due tomorrow' : `Due in ${days} days`
}
