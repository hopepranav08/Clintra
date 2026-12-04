import clsx from "clsx";
import type { HTMLAttributes, ReactNode } from "react";
import { Icon, type IconName } from "./Icon";

type Props = HTMLAttributes<HTMLElement> & {
  title?: ReactNode;
  icon?: IconName;
  tone?: "sun" | "cyan" | "lime" | "lavender" | "red";
  flat?: boolean;
  actions?: ReactNode;
  as?: "section" | "div" | "article" | "aside";
  /** Layout classes for the content area (below the title bar). */
  bodyClassName?: string;
};

export function Panel({
  title,
  icon,
  tone,
  flat,
  actions,
  as: Tag = "section",
  className,
  bodyClassName,
  children,
  ...rest
}: Props) {
  return (
    <Tag className={clsx("px-panel", tone && `tone-${tone}`, flat && "flat", className)} {...rest}>
      {title && (
        <header className="px-panel-title">
          {icon && <Icon name={icon} size={14} />}
          <span className="truncate">{title}</span>
          {actions ? (
            <span className="ml-auto flex items-center gap-1">{actions}</span>
          ) : (
            <span className="dots" aria-hidden>
              <i />
              <i />
              <i />
            </span>
          )}
        </header>
      )}
      <div className={bodyClassName}>{children}</div>
    </Tag>
  );
}

export function Badge({
  tone,
  className,
  children,
  icon,
}: {
  tone?: "sun" | "cyan" | "lime" | "lavender" | "red" | "solid";
  className?: string;
  icon?: IconName;
  children: ReactNode;
}) {
  return (
    <span className={clsx("px-badge", tone, className)}>
      {icon && <Icon name={icon} size={10} />}
      {children}
    </span>
  );
}

export function Dots() {
  return (
    <span className="px-dots" aria-hidden>
      <i />
      <i />
      <i />
    </span>
  );
}
