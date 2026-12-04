import clsx from "clsx";
import { forwardRef, type ButtonHTMLAttributes, type ReactNode } from "react";
import { Icon, type IconName } from "./Icon";

export type ButtonProps = ButtonHTMLAttributes<HTMLButtonElement> & {
  variant?: "default" | "sun" | "solid" | "ghost" | "danger";
  size?: "sm" | "md" | "lg";
  icon?: IconName;
  busy?: boolean;
  children?: ReactNode;
};

export const Button = forwardRef<HTMLButtonElement, ButtonProps>(function Button(
  { variant = "default", size = "md", icon, busy, className, children, disabled, type, ...rest },
  ref,
) {
  const iconOnly = !children;
  return (
    <button
      ref={ref}
      type={type ?? "button"}
      className={clsx(
        "px-btn",
        variant !== "default" && variant,
        size !== "md" && size,
        iconOnly && "icon-only",
        className,
      )}
      disabled={disabled || busy}
      aria-busy={busy || undefined}
      {...rest}
    >
      {busy ? (
        <span className="px-dots" aria-hidden>
          <i />
          <i />
          <i />
        </span>
      ) : (
        icon && <Icon name={icon} size={size === "sm" ? 12 : 16} />
      )}
      {children}
    </button>
  );
});
