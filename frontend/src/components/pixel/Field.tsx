import clsx from "clsx";
import { forwardRef, useId, type InputHTMLAttributes, type TextareaHTMLAttributes } from "react";

type FieldProps = InputHTMLAttributes<HTMLInputElement> & { label: string; error?: string; hint?: string };

export const Field = forwardRef<HTMLInputElement, FieldProps>(function Field(
  { label, error, hint, className, id, ...rest },
  ref,
) {
  const auto = useId();
  const inputId = id ?? auto;
  const describedBy = error ? `${inputId}-err` : hint ? `${inputId}-hint` : undefined;
  return (
    <div className={className}>
      <label htmlFor={inputId} className="px-label">
        {label}
      </label>
      <input
        ref={ref}
        id={inputId}
        className="px-input"
        aria-invalid={error ? true : undefined}
        aria-describedby={describedBy}
        {...rest}
      />
      {error ? (
        <p id={`${inputId}-err`} className="px-field-error" role="alert">
          {error}
        </p>
      ) : (
        hint && (
          <p id={`${inputId}-hint`} className="muted mt-1 text-sm">
            {hint}
          </p>
        )
      )}
    </div>
  );
});

export const TextArea = forwardRef<
  HTMLTextAreaElement,
  TextareaHTMLAttributes<HTMLTextAreaElement> & { label?: string }
>(function TextArea({ label, className, id, ...rest }, ref) {
  const auto = useId();
  const areaId = id ?? auto;
  return (
    <div className={className}>
      {label && (
        <label htmlFor={areaId} className="px-label">
          {label}
        </label>
      )}
      <textarea ref={ref} id={areaId} className={clsx("px-textarea")} {...rest} />
    </div>
  );
});
