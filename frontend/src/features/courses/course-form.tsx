import type { FormEvent } from 'react'

import { Button } from '../../components/ui/button'
import { SelectField, TextField } from '../../components/ui/field'
import { fieldErrors, FormError } from '../../components/ui/states'
import type { Course, ExamFormat, Semester } from '../../lib/api'
import { fromLocalInput, toLocalInput } from '../../lib/dates'
import { formOptional, formText } from '../../lib/form'
import { useSaveCourse } from './queries'

export const formatNames: Record<ExamFormat, string> = {
  written: 'Written answers',
  mcq: 'Multiple choice',
  mixed: 'Written and multiple choice',
  practical: 'Practical or lab',
  oral: 'Oral (viva)',
}

type Props = {
  course?: Course
  semesters: Semester[]
  semesterId?: string
  onSaved: (course: Course) => void
}

export function CourseForm({ course, semesters, semesterId, onSaved }: Props) {
  const save = useSaveCourse(course?.id, onSaved)
  const errors = fieldErrors(save.error)

  function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault()
    const form = new FormData(event.currentTarget)
    const examInput = formText(form, 'exam_at')
    const grade = formText(form, 'target_grade')
    save.mutate({
      semester_id: formText(form, 'semester_id'),
      title: formText(form, 'title'),
      code: formOptional(form, 'code'),
      // Send an untouched date exactly as stored, because the field drops seconds.
      exam_at:
        course && examInput === toLocalInput(course.exam_at)
          ? course.exam_at
          : fromLocalInput(examInput),
      exam_format: formOptional(form, 'exam_format') as ExamFormat | null,
      target_grade: grade ? Number(grade) : null,
    })
  }

  return (
    <form onSubmit={submit} className="space-y-5">
      <FormError error={save.error} />
      <TextField label="Course title" name="title" required maxLength={160} defaultValue={course?.title} error={errors.title} />
      <div className="grid gap-5 sm:grid-cols-2">
        <TextField label="Course code (optional)" name="code" maxLength={30} defaultValue={course?.code ?? ''} error={errors.code} />
        <SelectField
          label="Semester"
          name="semester_id"
          required
          defaultValue={course?.semester_id ?? semesterId ?? semesters[0]?.id}
          error={errors.semester_id}
        >
          {semesters.map((s) => (
            <option key={s.id} value={s.id}>
              {s.name}
            </option>
          ))}
        </SelectField>
      </div>
      <TextField
        label="Exam date and time (optional)"
        name="exam_at"
        type="datetime-local"
        defaultValue={toLocalInput(course?.exam_at ?? null)}
        error={errors.exam_at}
      />
      <div className="grid gap-5 sm:grid-cols-2">
        <SelectField label="Exam format" name="exam_format" defaultValue={course?.exam_format ?? ''} error={errors.exam_format}>
          <option value="">Not known yet</option>
          {Object.entries(formatNames).map(([value, name]) => (
            <option key={value} value={value}>
              {name}
            </option>
          ))}
        </SelectField>
        <TextField
          label="Target grade, % (optional)"
          name="target_grade"
          type="number"
          min={1}
          max={100}
          step="any"
          defaultValue={course?.target_grade ?? ''}
          error={errors.target_grade}
        />
      </div>
      <Button type="submit" busy={save.isPending} className="w-full">
        {course ? 'Save changes' : 'Add course'}
      </Button>
    </form>
  )
}
