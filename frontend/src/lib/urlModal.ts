import { useLocation, useNavigate, type To } from "react-router";

/** The search string with one parameter set, or removed when value is null. */
export function searchWith(search: string, name: string, value: string | null) {
  const params = new URLSearchParams(search);
  if (value) params.set(name, value);
  else params.delete(name);
  const text = params.toString();
  return text ? `?${text}` : "";
}

/** A modal whose open state lives in the address (?name=value): Back closes it, a reload keeps it,
 *  and the link can be shared. Links that open it carry state { modal: name }, so closing steps back
 *  instead of adding a history entry that Back would reopen. */
export function useUrlModal(name: string) {
  const location = useLocation();
  const navigate = useNavigate();
  const value = new URLSearchParams(location.search).get(name);
  const to = (next: string): To => ({ search: searchWith(location.search, name, next) });
  const open = (next: string) => navigate(to(next), { state: { modal: name }, preventScrollReset: true });
  const close = () => {
    if ((location.state as { modal?: string } | null)?.modal === name) navigate(-1);
    else navigate({ search: searchWith(location.search, name, null) }, { replace: true, preventScrollReset: true });
  };
  return { value, to, open, close };
}
