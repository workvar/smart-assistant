import { gql, gqlUpload, GraphQLError } from "../api/client";

function mockFetch(body: unknown) {
  const fn = vi.fn().mockResolvedValue({ status: 200, statusText: "OK", json: async () => body });
  vi.stubGlobal("fetch", fn);
  return fn;
}

afterEach(() => vi.unstubAllGlobals());

describe("GraphQL client", () => {
  it("returns data", async () => {
    mockFetch({ data: { ok: true } });
    await expect(gql("query { ok }")).resolves.toEqual({ ok: true });
  });

  it("turns GraphQL errors into exceptions", async () => {
    mockFetch({ errors: [{ message: "device is busy" }] });
    await expect(gql("mutation { x }")).rejects.toThrow(GraphQLError);
  });

  it("builds a multipart upload per the GraphQL multipart spec", async () => {
    const fetchFn = mockFetch({ data: { uploadDocuments: [] } });
    const file = new File(["hello"], "notes.txt");
    await gqlUpload("mutation($files: [Upload!]!) { x }", { kind: "positive" }, "files", [file]);
    const form = fetchFn.mock.calls[0][1].body as FormData;
    expect(JSON.parse(form.get("operations") as string).variables).toEqual({ kind: "positive", files: [null] });
    expect(JSON.parse(form.get("map") as string)).toEqual({ 0: ["variables.files.0"] });
    expect((form.get("0") as File).name).toBe("notes.txt");
  });
});
