import { Link } from 'react-router'

import type { PassageRef } from '../lib/api'

/** Words from a student's document, with a link to their page. */
export function Passage({ courseId, passage, title }: { courseId: string; passage: PassageRef; title?: string }) {
  return (
    <div className="mt-3 border-l-4 border-line pl-3 wrap-anywhere">
      {title && <p className="font-semibold">{title}</p>}
      <p>“{passage.quote}”</p>
      <Link
        to={`/courses/${courseId}/materials/${passage.material_id}?page=${passage.page_no}`}
        className="text-sm font-semibold text-brand underline"
      >
        {passage.material_name}, {passage.page_label}
      </Link>
    </div>
  )
}
