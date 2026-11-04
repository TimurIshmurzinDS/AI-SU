import React from "react";
import ReactDOM from "react-dom/client";

import {
  BrowserRouter,
} from "react-router-dom";

import App from "./App";

import {
  AuthProvider,
} from "./auth/AuthContext";

import LanguageSync from "./components/LanguageSync";

import "./i18n";
import "./styles.css";
import "./components/hydrology-tokens.css";
import "./components/AppLayout.v19.css";


ReactDOM.createRoot(
  document.getElementById("root")!
).render(
  <React.StrictMode>
    <BrowserRouter>
      <AuthProvider>
        <LanguageSync />
        <App />
      </AuthProvider>
    </BrowserRouter>
  </React.StrictMode>
);
