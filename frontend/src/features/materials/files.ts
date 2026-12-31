import type { Category, Material } from '../../lib/api'

export type PickedFile = { file: File; path: string }

export const ACCEPT = '.pdf,.docx,.doc,.pptx,.ppt,.xlsx,.csv,.txt,.png,.jpg,.jpeg,.zip'
export const MAX_FILES = 500
export const MAX_BYTES = 500 * 1024 * 1024

export const categoryNames: Record<Category, string> = {
  lecture: 'Lecture',
  textbook: 'Textbook',
  handwritten: 'Handwritten notes',
  assignment: 'Assignment',
  lab_manual: 'Lab manual',
  past_paper: 'Past paper',
  syllabus: 'Syllabus',
  other: 'Other',
}

export const fromInput = (list: FileList | null): PickedFile[] =>
  Array.from(list ?? []).map((file) => ({ file, path: file.webkitRelativePath || file.name }))

/** Files from a drop, including everything inside dropped folders. */
export async function fromDrop(items: DataTransferItemList): Promise<PickedFile[]> {
  // The list is emptied after the first wait, so take every entry first.
  const entries = Array.from(items, (item) => item.webkitGetAsEntry()).filter((e) => e !== null)
  return (await Promise.all(entries.map(readEntry))).flat()
}

async function readEntry(entry: FileSystemEntry): Promise<PickedFile[]> {
  if (entry.isFile) {
    const file = await new Promise<File>((resolve, reject) =>
      (entry as FileSystemFileEntry).file(resolve, reject),
    )
    return [{ file, path: entry.fullPath.replace(/^\//, '') }]
  }
  const reader = (entry as FileSystemDirectoryEntry).createReader()
  const found: PickedFile[] = []
  for (;;) {
    // A browser gives at most 100 entries at a time.
    const some = await new Promise<FileSystemEntry[]>((resolve, reject) =>
      reader.readEntries(resolve, reject),
    )
    if (!some.length) return found
    found.push(...(await Promise.all(some.map(readEntry))).flat())
  }
}

export function sizeProblem(files: PickedFile[]): string | null {
  if (files.length > MAX_FILES) return `Choose at most ${MAX_FILES} files at once.`
  if (files.reduce((sum, { file }) => sum + file.size, 0) > MAX_BYTES)
    return 'Choose at most 500 MB at once.'
  return null
}

export function formatSize(bytes: number): string {
  if (bytes < 1024 * 1024) return `${Math.max(1, Math.round(bytes / 1024))} KB`
  return `${(bytes / 1024 / 1024).toFixed(1)} MB`
}

export function byFolder(materials: Material[]): [string, Material[]][] {
  const folders = new Map<string, Material[]>()
  for (const m of materials) folders.set(m.folder, [...(folders.get(m.folder) ?? []), m])
  return [...folders].sort(([a], [b]) => a.localeCompare(b))
}

export type TextPart =
  | { kind: 'heading' | 'text'; text: string }
  | { kind: 'table'; rows: string[][] }

/** Page text uses "## " for a heading and Markdown rows for a table. */
export function parsePage(text: string): TextPart[] {
  return text
    .split('\n\n')
    .filter((part) => part.trim())
    .flatMap((part): TextPart[] => {
      const lines = part.trim().split('\n')
      if (lines[0].startsWith('## ')) {
        const rest = lines.slice(1).join('\n')
        const heading: TextPart = { kind: 'heading', text: lines[0].slice(3) }
        return rest ? [heading, { kind: 'text', text: rest }] : [heading]
      }
      if (lines.length > 1 && lines.every((l) => l.startsWith('| ') && l.endsWith(' |')))
        return [{ kind: 'table', rows: lines.filter((_, i) => i !== 1).map(cells) }]
      return [{ kind: 'text', text: part.trim() }]
    })
}

const cells = (line: string) =>
  line
    .slice(2, -2)
    .split(/(?<!\\)\s*\|\s*/)
    .map((cell) => cell.replaceAll('\\|', '|'))
