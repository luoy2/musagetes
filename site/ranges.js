// For Cloudflare alone, and only for the film (wrangler.json says so): it gives a file out whole whatever part is asked for, and Safari plays no film that comes like that.
export default {
  async fetch(ask, env) {
    const h = new Headers(ask.headers), part = ask.method === "GET" && /^bytes=(\d*)-(\d*)$/i.exec(h.get("Range") || ""), same = h.get("If-Range");
    h.delete("Range"); h.delete("If-Range");
    const whole = await env.ASSETS.fetch(new Request(ask.url, { method: ask.method, headers: h }));
    if (whole.status !== 200) return whole;                                    // also every address that is not there
    const say = new Headers(whole.headers); say.set("Accept-Ranges", "bytes");
    if (!part || (!part[1] && !part[2]) || (same !== null && (same.startsWith("W/") || same !== whole.headers.get("ETag")))) return new Response(whole.body, { headers: say });
    const all = await whole.arrayBuffer(), n = all.byteLength, last = part[1] && part[2] ? Math.min(+part[2], n - 1) : n - 1, first = part[1] ? +part[1] : Math.max(0, n - part[2]);
    say.delete("Content-Length");
    if (part[1] && part[2] && +part[2] < +part[1]) return new Response(all, { headers: say });                  // no range at all, so it does not count
    if (first >= n) { say.set("Content-Range", `bytes */${n}`); return new Response(null, { status: 416, headers: say }); }
    say.set("Content-Range", `bytes ${first}-${last}/${n}`); return new Response(all.slice(first, last + 1), { status: 206, headers: say });
  },
};
