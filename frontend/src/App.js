import { BrowserRouter, Navigate, Route, Routes } from "react-router-dom";
import { useState } from "react";
import { useQuery } from "@tanstack/react-query";
import { api, get, errorText } from "@/lib/api";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Failed, Loading, Panel } from "@/components/bits";
import { Shell } from "@/components/Shell";
import Welcome from "@/pages/Welcome";
import Queue from "@/pages/Queue";
import Claim from "@/pages/Claim";
import FraudMap from "@/pages/FraudMap";
import Simulator from "@/pages/Simulator";
import Performance from "@/pages/Performance";
import Evals from "@/pages/Evals";
import AuditLog from "@/pages/AuditLog";
import Team from "@/pages/Team";
import Batch from "@/pages/Batch";
import Scorecard from "@/pages/Scorecard";
import Handwriting from "@/pages/Handwriting";

function Login() {
  const [error, setError] = useState("");
  async function submit(event) {
    event.preventDefault();
    try {
      await api.post("/auth/login", Object.fromEntries(new FormData(event.currentTarget)));
      window.location.replace("/");
    } catch (e) { setError(errorText(e)); }
  }
  return <main className="flex min-h-screen items-center justify-center bg-primary p-4">
    <Panel className="w-full max-w-sm p-8">
      <h1 className="display mb-6 text-3xl font-extrabold">Starr <span className="text-orange-600">Claims</span></h1>
      <form onSubmit={submit} className="space-y-4">
        <label className="block">Work email<Input required name="email" type="email" autoComplete="username" /></label>
        <label className="block">Password<Input required name="password" type="password" autoComplete="current-password" /></label>
        {error && <p role="alert">{error}</p>}
        <Button className="w-full">Sign in</Button>
        <p className="text-sm text-muted-foreground">Contact your administrator for access or a password reset.</p>
      </form>
    </Panel>
  </main>;
}

function Root() {
  const me = useQuery({ queryKey: ["me"], queryFn: () => get("/me"), retry: false });
  if (me.isLoading) return <Loading />;
  if (me.data) return <Shell />;
  if (me.error?.response?.status !== 401) return <Failed text="Account service unavailable. Refresh to retry." />;
  return window.location.pathname === "/" ? <Welcome /> : <Navigate to="/sign-in" replace />;
}

export default function App() {
  return (
    <BrowserRouter>
        <Routes>
          <Route path="/sign-in" element={<Login />} />
          <Route element={<Root />}>
            <Route index element={<Queue />} />
            <Route path="claims/:id" element={<Claim />} />
            <Route path="batch" element={<Batch />} />
            <Route path="scorecard" element={<Scorecard />} />
            <Route path="fraud" element={<FraudMap />} />
            <Route path="simulator" element={<Simulator />} />
            <Route path="performance" element={<Performance />} />
            <Route path="evals" element={<Evals />} />
            <Route path="handwriting" element={<Handwriting />} />
            <Route path="audit" element={<AuditLog />} />
            <Route path="team" element={<Team />} />
            <Route path="*" element={<Navigate to="/" replace />} />
          </Route>
        </Routes>
    </BrowserRouter>
  );
}
