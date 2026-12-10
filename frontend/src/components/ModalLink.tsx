import type { ReactNode } from "react";
import { Link } from "react-router";
import { useUrlModal } from "@/lib/urlModal";

/** A link that opens a modal kept in the address (see useUrlModal). A middle click still opens it in a new tab. */
export function ModalLink({ name, value, className, children }: { name: string; value: string; className?: string; children: ReactNode }) {
  const { to } = useUrlModal(name);
  return (
    <Link className={className} to={to(value)} state={{ modal: name }} preventScrollReset>
      {children}
    </Link>
  );
}
