import { useEffect, useState } from "react";
import { Navigate, useLocation, useNavigate } from "react-router-dom";
import { useAuth } from "../context/AuthContext.jsx";
import DashboardHeader from "../components/dashboard/DashboardHeader.jsx";
import DashboardBody from "../components/dashboard/DashboardBody.jsx";
import DashboardFooter from "../components/dashboard/DashboardFooter.jsx";
import DocumentsWorkspace from "./DocumentsWorkspace.jsx";
import AskWorkspace from "./AskWorkspace.jsx";
import ProfileSettings from "./ProfileSettings.jsx";
import "../components/dashboard/dashboard.css";
import "../components/dashboard/account.css";

export default function Workspace() {
  const { user, signOut } = useAuth();
  const location = useLocation();
  const navigate = useNavigate();
  const name = user?.name || user?.email || "there";
  const firstName = name.trim().split(/\s+/)[0];
  const [activeView, setActiveView] = useState(
    location.hash === "#documents" ? "Documents" : location.hash === "#ask" ? "Ask উপলব্ধি" : "Dashboard",
  );
  const [initialDocumentId, setInitialDocumentId] = useState(null);

  const onSignOut = () => {
    signOut();
    navigate("/login", { replace: true });
  };

  const handleNavigate = (view) => {
    if (view === "Documents") { setActiveView("Documents"); navigate("/workspace#documents"); }
    else if (view === "Ask উপলব্ধি") { setActiveView("Ask উপলব্ধি"); navigate("/workspace#ask"); }
    else if (view === "Dashboard") { setActiveView("Dashboard"); navigate("/dashboard"); }
    else if (view === "Profile") { setActiveView("Profile"); navigate("/workspace#profile"); }
    else if (view === "Settings") { setActiveView("Settings"); navigate("/workspace#settings"); }
    else if (view === "Help") { setActiveView("Help"); navigate("/contact"); }
    else if (view === "Sign out") onSignOut();
  };

  useEffect(() => {
    if (location.hash === "#documents") setActiveView("Documents");
    else if (location.hash === "#ask") setActiveView("Ask উপলব্ধি");
    else if (location.hash === "#profile") setActiveView("Profile");
    else if (location.hash === "#settings") setActiveView("Settings");
    else setActiveView("Dashboard");
  }, [location.hash]);

  if (!user) return <Navigate to="/login" replace state={{ from: location.pathname }} />;

  return (
    <div className="dashboard-app">
      <DashboardHeader onNavigate={handleNavigate} activeView={activeView} user={user} />
      {activeView === "Dashboard" && <DashboardBody onNavigate={handleNavigate} userName={firstName} onSignOut={onSignOut} />}
      {activeView === "Documents" && <DocumentsWorkspace onAskDocument={(document) => { setInitialDocumentId(document?.id || null); handleNavigate("Ask উপলব্ধি"); }} />}
      {activeView === "Ask উপলব্ধি" && <AskWorkspace initialDocumentId={initialDocumentId} />}
      {activeView === "Profile" && <ProfileSettings mode="Profile" />}
      {activeView === "Settings" && <ProfileSettings mode="Settings" />}
      <DashboardFooter />
    </div>
  );
}
