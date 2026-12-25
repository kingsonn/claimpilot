const GOOD = /\.(pdf|jpe?g|png|webp|tiff?)$/i;
const MAX = 25 * 1024 * 1024;

const readAll = (reader) => new Promise((resolve, reject) => {
  const all = [];
  const next = () => reader.readEntries((batch) => { if (batch.length) { all.push(...batch); next(); } else resolve(all); }, reject);
  next();
});

const walk = async (entry, path) => {
  if (entry.isFile) return [{ path: path + entry.name, file: await new Promise((ok, no) => entry.file(ok, no)) }];
  const children = await readAll(entry.createReader());
  return (await Promise.all(children.map((c) => walk(c, `${path}${entry.name}/`)))).flat();
};

export const fromDrop = async (dataTransfer) => {
  const entries = [...dataTransfer.items].map((i) => i.webkitGetAsEntry?.()).filter(Boolean);
  return (await Promise.all(entries.map((e) => walk(e, "")))).flat();
};

export const fromInput = (files) => [...files].map((file) => ({ path: file.webkitRelativePath || file.name, file }));

const readList = async (file) => {
  const [head, ...lines] = (await file.text()).replace(/^\uFEFF/, "").split(/\r?\n/).filter((l) => l.trim());
  const cells = (l) => l.split(/[,;\t]/).map((c) => c.trim().replace(/^"|"$/g, ""));
  const cols = cells(head || "").map((c) => c.toLowerCase().replace(/[\s_]+(number|no|id)?$/, "").replace(/[\s_]/g, ""));
  const at = (name) => cols.findIndex((c) => c.startsWith(name));
  const [id, policy, network] = [at("claim"), at("policy"), at("network")];
  if (id < 0) return {};
  return Object.fromEntries(lines.map(cells).map((c) => [c[id], { policy: c[policy] || "", network: /^(yes|true|1)$/i.test(c[network]) ? "yes" : /^(no|false|0)$/i.test(c[network]) ? "no" : "unknown" }]));
};

/** One folder per claim. A folder that holds only files is one claim. An optional .csv gives policy numbers. */
export const groupClaims = async (items) => {
  const visible = items.filter(({ path }) => !path.split("/").some((p) => p.startsWith(".") || p === "__MACOSX"));
  const list = Object.assign({}, ...(await Promise.all(visible.filter(({ path }) => /\.csv$/i.test(path)).map(({ file }) => readList(file)))));
  const nested = new Set(visible.map(({ path }) => path.split("/")).filter((p) => p.length > 2).map((p) => p[0]));
  const groups = new Map();
  const ignored = [];
  visible.filter(({ path }) => !/\.csv$/i.test(path)).forEach(({ path, file }) => {
    const parts = path.split("/");
    const claim = parts.length === 1 || (nested.has(parts[0]) && parts.length === 2) ? null : nested.has(parts[0]) ? parts[1] : parts[0];
    if (!claim) return ignored.push(`${path}: not inside a claim folder`);
    if (!GOOD.test(path)) return ignored.push(`${path}: not a PDF or photo`);
    if (file.size > MAX) return ignored.push(`${path}: larger than 25 MB`);
    if (!groups.has(claim)) groups.set(claim, []);
    return groups.get(claim).push(file);
  });
  const claims = [...groups].map(([name, files]) => ({ key: name, claimId: name.slice(0, 60), policy: list[name]?.policy || "", network: list[name]?.network || "unknown", files }));
  return { claims: claims.sort((a, b) => a.key.localeCompare(b.key, "en", { numeric: true })), ignored };
};
