from django import forms

INPUT_CLASS = (
    "block w-full rounded-lg border border-slate-300 bg-white px-3.5 py-2.5 "
    "text-sm text-slate-900 placeholder-slate-400 shadow-sm transition "
    "focus:border-indigo-500 focus:outline-none focus:ring-2 focus:ring-indigo-500/20 "
    "disabled:cursor-not-allowed disabled:bg-slate-50 disabled:text-slate-500"
)

SELECT_CLASS = (
    "block w-full rounded-lg border border-slate-300 bg-white px-3.5 py-2.5 "
    "text-sm text-slate-900 shadow-sm transition "
    "focus:border-indigo-500 focus:outline-none focus:ring-2 focus:ring-indigo-500/20 "
    "disabled:cursor-not-allowed disabled:bg-slate-50 disabled:text-slate-500"
)

TEXTAREA_CLASS = (
    "block w-full rounded-lg border border-slate-300 bg-white px-3.5 py-2.5 "
    "text-sm text-slate-900 placeholder-slate-400 shadow-sm transition "
    "focus:border-indigo-500 focus:outline-none focus:ring-2 focus:ring-indigo-500/20 "
    "disabled:cursor-not-allowed disabled:bg-slate-50 disabled:text-slate-500"
)

CHECKBOX_CLASS = (
    "h-4 w-4 rounded border-slate-300 text-indigo-600 transition "
    "focus:ring-2 focus:ring-indigo-500/20 disabled:cursor-not-allowed disabled:opacity-60"
)


def style_form_fields(form):
    """Apply consistent Tailwind utility classes to every field widget in a form."""
    for field in form.fields.values():
        widget = field.widget
        if isinstance(widget, forms.CheckboxInput):
            css = CHECKBOX_CLASS
        elif isinstance(widget, (forms.Select, forms.SelectMultiple)):
            css = SELECT_CLASS
        elif isinstance(widget, forms.Textarea):
            css = TEXTAREA_CLASS
        elif isinstance(widget, forms.CheckboxSelectMultiple):
            css = CHECKBOX_CLASS
        else:
            css = INPUT_CLASS
        widget.attrs["class"] = css
