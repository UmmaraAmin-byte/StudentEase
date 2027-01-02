import { Link } from 'react-router'

import { counted, useCourseGrades } from '../marks/course-grades'
import { gpa } from '../marks/grades'

/** The grades the student is heading for. Silent without marks, and if they cannot be loaded. */
export function GradeGlance() {
  const { grades } = useCourseGrades()
  const known = grades?.filter((g) => g.band) ?? []
  if (!known.length) return null
  return (
    <section aria-labelledby="grades" className="mt-10">
      <div className="flex flex-wrap items-baseline justify-between gap-x-4">
        <h2 id="grades" className="text-2xl font-bold">
          Heading for
        </h2>
        <Link to="/grades" className="font-semibold text-brand underline">
          GPA {gpa(counted(known))!.toFixed(2)}
        </Link>
      </div>
      <ul className="mt-3 divide-y divide-line rounded-2xl border border-line bg-surface">
        {known.map((g) => (
          <li key={g.course.id}>
            <Link to={`/courses/${g.course.id}/marks`} className="flex min-h-12 items-center justify-between gap-4 px-5 py-2 hover:bg-page">
              <span className="font-semibold wrap-anywhere">{g.course.title}</span>
              <span className="font-display text-2xl font-extrabold">{g.band!.letter}</span>
            </Link>
          </li>
        ))}
      </ul>
    </section>
  )
}
