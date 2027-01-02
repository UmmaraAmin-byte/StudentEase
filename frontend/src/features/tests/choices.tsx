import { useRef } from 'react'

import { Button } from '../../components/ui/button'

const MANY = 8

type ChoicesProps = { legend: string; name: string; options: [string, string][]; start: string[] }

/** Checkboxes, with a way to set all of them. */
export function Choices({ legend, name, options, start }: ChoicesProps) {
  const box = useRef<HTMLFieldSetElement>(null)
  const setAll = (on: boolean) =>
    box.current?.querySelectorAll('input').forEach((input) => {
      input.checked = on
    })
  return (
    <fieldset ref={box}>
      <legend className="mb-1 font-semibold">{legend}</legend>
      {options.length > MANY && (
        <div className="-ml-4 flex flex-wrap">
          <Button variant="quiet" onClick={() => setAll(true)}>
            Choose all {options.length}
          </Button>
          <Button variant="quiet" onClick={() => setAll(false)}>
            Choose none
          </Button>
        </div>
      )}
      <div className="grid max-h-64 gap-x-6 overflow-y-auto sm:grid-cols-2">
        {options.map(([value, label]) => (
          <label key={value} className="flex min-h-11 items-center gap-3">
            <input
              type="checkbox"
              name={name}
              value={value}
              defaultChecked={start.includes(value)}
              className="size-5 shrink-0 accent-brand"
            />
            <span className="wrap-anywhere">{label}</span>
          </label>
        ))}
      </div>
    </fieldset>
  )
}
