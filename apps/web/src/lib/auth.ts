import { supabase } from "./supabase";

/** Start GitHub sign-in. Supabase sends the browser to GitHub and back to the app's root,
 *  where the session gate picks the new session up. Sign-up and log-in are the same call:
 *  the first sign-in creates the account. Resolves with an error message, or never (redirect). */
export async function signInWithGitHub(): Promise<string | null> {
  const { error } = await supabase.auth.signInWithOAuth({
    provider: "github",
    options: { redirectTo: window.location.origin },
  });
  return error ? error.message : null;
}

/** The message of a failed sign-in, when GitHub or Supabase sent the browser back with one
 *  (as `error_description` in the query or the hash). */
export function authErrorFromUrl(url: URL): string | null {
  const read = (params: URLSearchParams) => params.get("error_description") ?? params.get("error");
  return read(url.searchParams) ?? read(new URLSearchParams(url.hash.slice(1)));
}
