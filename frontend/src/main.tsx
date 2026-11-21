import "@fontsource-variable/inter";
import "@fontsource/jetbrains-mono/400.css";
import "@fontsource/jetbrains-mono/600.css";
import "./index.css";
import React from "react";
import ReactDOM from "react-dom/client";
import { BrowserRouter, Route, Routes } from "react-router-dom";
import { Layout } from "./components/Layout";
import { Toasts } from "./components/Toasts";
import { EventsProvider } from "./lib/events";
import { IdentityProvider } from "./lib/identity";
import Overview from "./pages/Overview";
import Live from "./pages/Live";
import Models from "./pages/Models";
import Alarms from "./pages/Alarms";
import AlarmDetail from "./pages/AlarmDetail";
import Agent from "./pages/Agent";
import AgentRun from "./pages/AgentRun";
import Recommendation from "./pages/Recommendation";
import Governance from "./pages/Governance";
import System from "./pages/System";

ReactDOM.createRoot(document.getElementById("root")!).render(
  <React.StrictMode>
    <BrowserRouter>
      <IdentityProvider>
        <EventsProvider>
          <Layout>
            <Routes>
              <Route path="/" element={<Overview />} />
              <Route path="/live" element={<Live />} />
              <Route path="/models" element={<Models />} />
              <Route path="/alarms" element={<Alarms />} />
              <Route path="/alarms/:id" element={<AlarmDetail />} />
              <Route path="/agent" element={<Agent />} />
              <Route path="/agent/runs/:id" element={<AgentRun />} />
              <Route path="/recommendations/:id" element={<Recommendation />} />
              <Route path="/governance" element={<Governance />} />
              <Route path="/system" element={<System />} />
              <Route path="*" element={<Overview />} />
            </Routes>
          </Layout>
          <Toasts />
        </EventsProvider>
      </IdentityProvider>
    </BrowserRouter>
  </React.StrictMode>,
);
