import axios from "axios";

export const api = axios.create({ baseURL: "/api", headers: { "X-ClaimPilot": "1" } });
api.interceptors.response.use(undefined, (error) => {
  if (error.response?.status === 401 && !["/me", "/auth/login"].includes(error.config?.url))
    window.location.replace("/sign-in");
  return Promise.reject(error);
});

export const get = (url, params) => api.get(url, { params }).then((r) => r.data);

export const errorText = (e) => {
  const d = e?.response?.data?.detail;
  if (typeof d === "string") return d;
  if (Array.isArray(d)) return d.map((x) => x.msg).join(". ");
  return "That did not work. Please try again.";
};

export const inr = (n) => (n === null || n === undefined ? "–" : `₹${Number(n).toLocaleString("en-IN", { maximumFractionDigits: 2 })}`);
export const when = (d) => (d ? new Date(d).toLocaleString("en-IN", { day: "numeric", month: "short", hour: "numeric", minute: "2-digit" }) : "–");
export const DECISION = { approve: "Approve", partial: "Pay part", reject: "Reject", query: "Needs a check" };
export const TYPE = { inpatient: "In-patient", daycare: "Day-care" };
export const SYNC = { pending: "Sending to core", sent: "Sent, checking", reconciled: "Confirmed by core", mismatch: "Core shows a different result", retrying: "Core busy, trying again", failed: "Core did not accept", processing: "Core is still processing", needs_check: "Core answer needs a check by hand" };
export const words = (s) => (s || "").replaceAll("_", " ").replace(/^./, (c) => c.toUpperCase());
