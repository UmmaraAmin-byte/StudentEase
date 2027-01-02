import type { Band, CourseMarks, GradedPart, Grading, Paper } from '../../lib/api'

/** One piece of graded work. `points` is what it counts, out of the 100 of the whole course. */
export type Piece = {
  part: number // its place in the parts of the course
  kind: GradedPart['kind']
  lab: boolean
  points: number
  outOf: number
  percent: number | null // null while the teacher has not marked it
}

export type Scale = Pick<Grading, 'bands' | 'rounds' | 'passes_apart'>
export type Guess = (piece: Piece) => number

const TINY = 1e-9

export const isLab = (kind: string) => kind.startsWith('lab_')

/** The practice test that prepares for a part of the course. Free parts have none. */
export const paperOf = (kind: GradedPart['kind']): Paper | null =>
  kind === 'other' || kind === 'lab_other' ? null : kind

export function pieces(course: Pick<CourseMarks, 'parts' | 'lab_share'>): Piece[] {
  return course.parts.flatMap((p, part) => {
    const lab = isLab(p.kind)
    const share = (lab ? course.lab_share : 100 - course.lab_share) / 100
    return p.marks.map((m) => ({
      part,
      kind: p.kind,
      lab,
      // The pieces of one part count the same, whatever their marks are out of.
      points: (share * p.weight) / p.marks.length,
      outOf: m.out_of,
      // While the student still types, it can be out of nothing.
      percent: m.got == null || !m.out_of ? null : (100 * m.got) / m.out_of,
    }))
  })
}

const sum = (numbers: number[]) => numbers.reduce((a, b) => a + b, 0)

/** What is earned, lost and still open, out of 100. */
export function standing(all: Piece[]) {
  const marked = all.filter((p) => p.percent != null)
  const earned = sum(marked.map((p) => (p.points * p.percent!) / 100))
  const open = sum(all.filter((p) => p.percent == null).map((p) => p.points))
  return { earned, open, lost: sum(all.map((p) => p.points)) - earned - open }
}

/** The average of what is marked, or null without any marks. */
export function average(all: Piece[]): number | null {
  const { earned, lost } = standing(all)
  return earned + lost > TINY ? (100 * earned) / (earned + lost) : null
}

const outcome = (all: Piece[], guess: Guess) => sum(all.map((p) => (p.points * (p.percent ?? guess(p))) / 100))

const roundedUp = (total: number, scale: Scale) => (scale.rounds ? Math.floor(total + 0.5 + TINY) : total + TINY)

export const bandOf = (total: number, scale: Scale): Band =>
  scale.bands.find((b) => roundedUp(total, scale) >= b.lowest) ?? scale.bands.at(-1)!

/** The lowest total that still gets the grade. With rounding, 79.5 is enough for 80. */
export const lowestTotal = (band: Band, scale: Scale) => Math.max(0, band.lowest - (scale.rounds && band.lowest ? 0.5 : 0))

const passes = (scale: Scale) => scale.bands.filter((b) => b.points > 0)

/** Theory and lab, each on its own scale of 100, if the university wants both to be passed. */
function halves(all: Piece[], scale: Scale): Piece[][] {
  const both = [all.filter((p) => !p.lab && p.points), all.filter((p) => p.lab && p.points)]
  return scale.passes_apart && both.every((half) => half.length) ? both : []
}

const worth = (half: Piece[]) => sum(half.map((p) => p.points))

export type Result = { total: number; band: Band; failed: 'theory' | 'lab' | null }

export function result(all: Piece[], guess: Guess, scale: Scale): Result {
  const total = outcome(all, guess)
  const pass = passes(scale).at(-1)
  const weak = halves(all, scale).findIndex(
    (half) => pass && roundedUp((100 * outcome(half, guess)) / worth(half), scale) < pass.lowest,
  )
  const band = weak < 0 ? bandOf(total, scale) : scale.bands.at(-1)!
  return { total, band, failed: weak < 0 ? null : weak ? 'lab' : 'theory' }
}

export type Need = { percent: number; state: 'safe' | 'possible' | 'impossible' }

/** What the chosen open pieces need, each the same, for a grade. The other open pieces go as guessed. */
export function needed(all: Piece[], chosen: (piece: Piece) => boolean, guess: Guess, band: Band, scale: Scale): Need {
  const asked = (p: Piece) => p.percent == null && chosen(p)
  const toReach = (group: Piece[], total: number) => {
    const free = group.filter(asked)
    const rest = total - outcome(group.filter((p) => !asked(p)), guess)
    if (rest <= TINY) return 0
    return free.length ? (100 * rest) / worth(free) : Infinity
  }
  let percent = toReach(all, lowestTotal(band, scale))
  const pass = passes(scale).at(-1)
  if (pass && band.points > 0)
    for (const half of halves(all, scale))
      percent = Math.max(percent, toReach(half, (lowestTotal(pass, scale) * worth(half)) / 100))
  return { percent, state: percent <= TINY ? 'safe' : percent <= 100 + TINY ? 'possible' : 'impossible' }
}

/** Up, so that the number shown is always enough. */
export const atLeast = (number: number, digits = 0) => Math.ceil(number * 10 ** digits - 1e-6) / 10 ** digits

/** For reading: one digit after the point, and none if it is zero. */
export const shown = (n: number) => String(Math.round(n * 10) / 10)

// --- GPA -------------------------------------------------------------------------------

export type Graded = { credits: number; points: number }

export const creditsOf = (list: Graded[]) => sum(list.map((c) => c.credits))

/** Σ(credit hours × grade points) / Σ(credit hours), over courses or over whole semesters. */
export function gpa(list: Graded[]): number | null {
  const credits = creditsOf(list)
  return credits ? sum(list.map((c) => c.credits * c.points)) / credits : null
}

/** The GPA that the credit hours after these must have on average. */
export function neededGpa(target: number, done: Graded[], degreeCredits: number): number | null {
  const credits = creditsOf(done)
  const left = degreeCredits - credits
  return left > 0 ? (target * degreeCredits - (gpa(done) ?? 0) * credits) / left : null
}
