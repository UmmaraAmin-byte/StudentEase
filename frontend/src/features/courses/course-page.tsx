import { useState } from 'react'
import { Link, useNavigate, useParams } from 'react-router'

import { Button } from '../../components/ui/button'
import { ConfirmDialog, Dialog } from '../../components/ui/dialog'
import { LoadError, Loading } from '../../components/ui/states'
import { ApiError } from '../../lib/api'
import { countdown, daysUntil, formatExam } from '../../lib/dates'
import { CourseMaterials } from '../materials/course-materials'
import { useSemesters } from '../semesters/queries'
import { CourseForm, formatNames } from './course-form'
import { useCourse, useDeleteCourse } from './queries'
import { FirstSteps } from './steps'

const places = [
  ['plan', 'Study plan', 'What to do each day until the exam.'],
  ['review', 'Review cards', 'Wrong answers and key sentences, until they stick.'],
  ['marks', 'Marks and grade', 'What you have, and what you need in the final.'],
  ['tests', 'Practice tests', 'Quizzes, assignments, midterms, finals and lab exams.'],
  ['assignments', 'Assignments', 'A first draft from your notes, in your own template.'],
  ['topics', 'Topics', 'What the exam covers and where your notes explain it.'],
  ['progress', 'Progress', 'What you know, and how ready you are.'],
  ['assistant', 'Ask a question', 'Answers from your documents, with the page.'],
  ['sheet', 'Revision sheet', 'The weakest topics on a few pages to print.'],
  ['agents', 'AI agents', 'Give a goal, such as a quiz on your weak topics.'],
] as const

export function CoursePage() {
  const { courseId = '' } = useParams()
  const navigate = useNavigate()
  const course = useCourse(courseId)
  const semesters = useSemesters()
  const [open, setOpen] = useState<'edit' | 'delete' | null>(null)
  const remove = useDeleteCourse(() => navigate('/semesters', { replace: true }))

  if (course.error instanceof ApiError && [404, 422].includes(course.error.status))
    return (
      <div className="py-16 text-center">
        <h1 className="text-3xl font-bold">This course does not exist</h1>
        <p className="mt-2 text-muted">It may have been deleted.</p>
        <Link to="/semesters" className="mt-4 inline-block font-semibold text-brand underline">
          See all courses
        </Link>
      </div>
    )
  if (course.error) return <LoadError error={course.error} onRetry={() => course.refetch()} />
  if (semesters.error) return <LoadError error={semesters.error} onRetry={() => semesters.refetch()} />
  if (!course.data || !semesters.data) return <Loading label="Loading course…" />

  const { title, code, exam_at, exam_format, target_grade, semester_id } = course.data
  const facts = [
    ['Exam', exam_at ? formatExam(exam_at) : 'No date set'],
    ['Format', exam_format ? formatNames[exam_format] : 'Not known yet'],
    ['Target grade', target_grade == null ? 'Not set' : `${target_grade}%`],
  ]

  return (
    <>
      <p className="text-muted">
        {[code, semesters.data.find((s) => s.id === semester_id)?.name].filter(Boolean).join(' · ')}
      </p>
      <div className="mt-1 flex flex-wrap items-start justify-between gap-4">
        <h1 className="max-w-3xl text-4xl font-extrabold tracking-tight wrap-anywhere">{title}</h1>
        <div className="flex gap-3">
          <Button variant="secondary" onClick={() => setOpen('edit')}>
            Edit course
          </Button>
          <Button variant="quiet" className="text-danger" onClick={() => setOpen('delete')}>
            Delete
          </Button>
        </div>
      </div>

      {exam_at && (
        <p className="mt-8 font-display text-5xl font-extrabold">
          <span className="marked">{countdown(daysUntil(exam_at))}</span>
        </p>
      )}
      <dl className="mt-8 grid gap-6 border-y border-line py-6 sm:grid-cols-3">
        {facts.map(([name, value]) => (
          <div key={name}>
            <dt className="text-sm text-muted">{name}</dt>
            <dd className="mt-1 text-lg font-semibold">{value}</dd>
          </div>
        ))}
      </dl>

      <FirstSteps courseId={courseId} onCoursePage />

      <nav aria-label="Course" className="mt-8">
        <ul className="grid grid-cols-2 gap-3 lg:grid-cols-4">
          {places.map(([path, name, text]) => (
            <li key={path} className="relative rounded-2xl border border-line bg-surface p-4 hover:bg-page">
              <Link
                to={`/courses/${courseId}/${path}`}
                className="text-lg font-bold text-brand underline-offset-4 after:absolute after:inset-0 after:rounded-2xl hover:underline"
              >
                {name}
              </Link>
              <p className="mt-1 text-sm text-muted">{text}</p>
            </li>
          ))}
        </ul>
      </nav>

      <CourseMaterials courseId={courseId} />

      <Dialog open={open === 'edit'} onClose={() => setOpen(null)} title="Edit course">
        <CourseForm course={course.data} semesters={semesters.data} onSaved={() => setOpen(null)} />
      </Dialog>
      <ConfirmDialog
        open={open === 'delete'}
        onClose={() => setOpen(null)}
        title="Delete this course?"
        description={`“${title}” with its exam settings, documents, tests and study plan will be deleted. This cannot be undone.`}
        action="Delete course"
        busy={remove.isPending}
        error={remove.error}
        onConfirm={() => remove.mutate(courseId)}
      />
    </>
  )
}
