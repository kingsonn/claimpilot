import { BrowserRouter, Navigate, Route, Routes } from "react-router-dom";
import { Show, SignIn, SignUp } from "@clerk/react";
import ClerkAuthProvider from "@/components/auth/ClerkAuthProvider";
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

const AuthPage = ({ children }) => <main className="flex min-h-screen items-center justify-center p-4">{children}</main>;
const Root = () => (<><Show when="signed-in"><Shell /></Show><Show when="signed-out"><Signed /></Show></>);
const Signed = () => (window.location.pathname === "/" ? <Welcome /> : <Navigate to="/sign-in" replace />);

export default function App() {
  return (
    <BrowserRouter>
      <ClerkAuthProvider>
        <Routes>
          <Route path="/sign-in/*" element={<AuthPage><SignIn routing="path" path="/sign-in" signUpUrl="/sign-up" withSignUp /></AuthPage>} />
          <Route path="/sign-up/*" element={<AuthPage><SignUp routing="path" path="/sign-up" signInUrl="/sign-in" /></AuthPage>} />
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
      </ClerkAuthProvider>
    </BrowserRouter>
  );
}
