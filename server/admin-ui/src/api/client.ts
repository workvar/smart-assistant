// Minimal GraphQL client: JSON requests, multipart uploads, readable errors.

export class GraphQLError extends Error {}

type Variables = Record<string, unknown>;

async function parse<T>(res: Response): Promise<T> {
  let body: { data?: T; errors?: { message: string }[] };
  try {
    body = await res.json();
  } catch {
    throw new GraphQLError(`Server returned ${res.status} ${res.statusText}`);
  }
  if (body.errors?.length) throw new GraphQLError(body.errors.map((e) => e.message).join("; "));
  if (!body.data) throw new GraphQLError("Empty response from server");
  return body.data;
}

export async function gql<T>(query: string, variables: Variables = {}): Promise<T> {
  const res = await fetch("/graphql", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ query, variables }),
  });
  return parse<T>(res);
}

/**
 * GraphQL multipart request (spec used by Strawberry). `files` is put at
 * `variables[fileVar]` as a list.
 */
export async function gqlUpload<T>(
  query: string,
  variables: Variables,
  fileVar: string,
  files: File[],
): Promise<T> {
  const form = new FormData();
  const vars = { ...variables, [fileVar]: files.map(() => null) };
  form.append("operations", JSON.stringify({ query, variables: vars }));
  const map: Record<string, string[]> = {};
  files.forEach((_, i) => (map[String(i)] = [`variables.${fileVar}.${i}`]));
  form.append("map", JSON.stringify(map));
  files.forEach((f, i) => form.append(String(i), f, f.name));
  const res = await fetch("/graphql", { method: "POST", body: form });
  return parse<T>(res);
}
