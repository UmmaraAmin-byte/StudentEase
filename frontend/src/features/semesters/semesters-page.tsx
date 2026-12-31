import { type FormEvent, useState } from 'react'
import { Link, useNavigate } from 'react-router'

import { Button } from '../../components/ui/button'
import { ConfirmDialog, Dialog } from '../../components/ui/dialog'
import { TextField } from '../../components/ui/field'
import { Empty, fieldErrors, FormError, LoadError, Loading } from '../../components/ui/states'
import type { Course, Semester } from '../../lib/api'
import { countdown, daysUntil, formatDay } from '../../lib/dates'
import { formText } from '../../lib/form'
import { CourseForm } from '../courses/course-form'
import { useCourses } from '../courses/queries'
import { useDeleteSemester, useSaveSemester, useSemesters } from './queries'

function SemesterForm({ semester, onSaved }: { semester?: Semester; onSaved: () => void }) {
  const save = useSaveSemester(semester?.id, onSaved)
  const errors = fieldErrors(save.error)

  function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault()
    const form = new FormData(event.currentTarget)
    save.mutate({
      name: formText(form, 'name'),
      starts_on: formText(form, 'starts_on'),
      ends_on: formText(form, 'ends_on'),
    })
  }

  return (
    <form onSubmit={submit} className="space-y-5">
      <FormError error={save.error} />
      <TextField label="Name" name="name" required maxLength={80} hint="For example, Fall 2026" defaultValue={semester?.name} error={errors.name} />
      <div className="grid gap-5 sm:grid-cols-2">
        <TextField label="Starts" name="starts_on" type="date" required defaultValue={semester?.starts_on} error={errors.starts_on} />
        <TextField label="Ends" name="ends_on" type="date" required defaultValue={semester?.ends_on} error={errors.ends_on} />
      </div>
      <Button type="submit" busy={save.isPending} className="w-full">
        {semester ? 'Save changes' : 'Add semester'}
      </Button>
    </form>
  )
}

function CourseRow({ course }: { course: Course }) {
  return (
    <li>
      <Link
        to={`/courses/${course.id}`}
        className="flex flex-wrap items-baseline justify-between gap-x-6 gap-y-1 px-5 py-4 hover:bg-page"
      >
        <span className="font-semibold wrap-anywhere">
          {course.title}
          {course.code && <span className="ml-2 font-normal text-muted">{course.code}</span>}
        </span>
        <span className="text-muted">
          {course.exam_at ? countdown(daysUntil(course.exam_at)) : 'No exam date'}
        </span>
      </Link>
    </li>
  )
}

type Open =
  | { kind: 'semester'; semester?: Semester }
  | { kind: 'course'; semester: Semester }
  | { kind: 'delete'; semester: Semester; count: number }

export function SemestersPage() {
  const semesters = useSemesters()
  const courses = useCourses()
  const navigate = useNavigate()
  const [open, setOpen] = useState<Open | null>(null)
  const close = () => setOpen(null)
  const remove = useDeleteSemester(close)

  const failed = semesters.error ? semesters : courses.error ? courses : null
  if (failed?.error) return <LoadError error={failed.error} onRetry={() => failed.refetch()} />
  if (!semesters.data || !courses.data) return <Loading label="Loading semesters…" />

  return (
    <>
      <div className="mb-8 flex flex-wrap items-center justify-between gap-4">
        <h1 className="text-4xl font-extrabold tracking-tight">Semesters</h1>
        <Button onClick={() => setOpen({ kind: 'semester' })}>Add semester</Button>
      </div>

      {semesters.data.length === 0 && (
        <Empty title="Start with your current semester">
          Add its name and dates. Then add the courses you are taking.
        </Empty>
      )}

      <div className="space-y-10">
        {semesters.data.map((semester) => {
          const own = courses.data.filter((c) => c.semester_id === semester.id)
          return (
            <section key={semester.id} aria-label={semester.name}>
              <div className="mb-3 flex flex-wrap items-end justify-between gap-3">
                <div>
                  <h2 className="text-2xl font-bold wrap-anywhere">{semester.name}</h2>
                  <p className="text-muted">
                    {formatDay(semester.starts_on)} to {formatDay(semester.ends_on)}
                  </p>
                </div>
                <div className="-ml-4 flex flex-wrap sm:ml-0">
                  <Button variant="quiet" onClick={() => setOpen({ kind: 'course', semester })}>
                    Add course
                  </Button>
                  <Button variant="quiet" onClick={() => setOpen({ kind: 'semester', semester })}>
                    Edit
                  </Button>
                  <Button
                    variant="quiet"
                    className="text-danger"
                    onClick={() => setOpen({ kind: 'delete', semester, count: own.length })}
                  >
                    Delete
                  </Button>
                </div>
              </div>
              {own.length ? (
                <ul className="divide-y divide-line overflow-hidden rounded-2xl border border-line bg-surface">
                  {own.map((course) => (
                    <CourseRow key={course.id} course={course} />
                  ))}
                </ul>
              ) : (
                <p className="rounded-2xl border border-dashed border-field px-5 py-6 text-muted">
                  No courses in this semester yet.
                </p>
              )}
            </section>
          )
        })}
      </div>

      <Dialog
        open={open?.kind === 'semester'}
        onClose={close}
        title={open?.kind === 'semester' && open.semester ? 'Edit semester' : 'Add semester'}
      >
        <SemesterForm semester={open?.kind === 'semester' ? open.semester : undefined} onSaved={close} />
      </Dialog>
      <Dialog open={open?.kind === 'course'} onClose={close} title="Add course">
        <CourseForm
          semesters={semesters.data}
          semesterId={open?.kind === 'course' ? open.semester.id : undefined}
          onSaved={(course) => navigate(`/courses/${course.id}`)}
        />
      </Dialog>
      <ConfirmDialog
        open={open?.kind === 'delete'}
        onClose={close}
        title="Delete this semester?"
        description={
          open?.kind === 'delete'
            ? `“${open.semester.name}” and its ${open.count === 1 ? '1 course' : `${open.count} courses`} will be deleted. This cannot be undone.`
            : undefined
        }
        action="Delete semester"
        busy={remove.isPending}
        error={remove.error}
        onConfirm={() => open?.kind === 'delete' && remove.mutate(open.semester.id)}
      />
    </>
  )
}
