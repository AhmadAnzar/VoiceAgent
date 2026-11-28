// Calls to the clinic API. The base address comes from the address the owner connected with.
import { load } from "./config.js";

export function apiBase() { return (load("dash.url") || "").replace(/dashboard-data\/?$/, ""); }

function parseReply(r) {
  return r.json().catch(function () { return {}; }).then(function (j) {
    if (r.status === 401 || r.status === 403) throw new Error("The access key was not accepted. Update it in Settings.");
    if (!r.ok) throw new Error((j && j.error) || "Something went wrong, please try again.");
    return j;
  });
}
function reach(err) { return err instanceof TypeError ? new Error("Can't reach the clinic server. Check that n8n is running.") : err; }
export function post(path, body) {
  return fetch(apiBase() + path, { method: "POST", headers: { "Authorization": "Bearer " + load("dash.key"), "Content-Type": "application/json" }, body: JSON.stringify(body) })
    .then(parseReply, function (e) { throw reach(e); });
}
export function getJson(path, params) {
  var q = Object.keys(params).map(function (k) { return encodeURIComponent(k) + "=" + encodeURIComponent(params[k]); }).join("&");
  return fetch(apiBase() + path + "?" + q, { headers: { "Authorization": "Bearer " + load("dash.key") } })
    .then(parseReply, function (e) { throw reach(e); });
}
