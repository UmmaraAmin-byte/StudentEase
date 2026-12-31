export const formText = (form: FormData, name: string) => String(form.get(name) ?? '').trim()

/** Empty means "not set", which the API stores as null. */
export const formOptional = (form: FormData, name: string) => formText(form, name) || null
