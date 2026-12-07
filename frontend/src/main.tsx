import React from "react";
import { createRoot } from "react-dom/client";
import { BrowserRouter } from "react-router-dom";
import App from "./App";
import "./index.css";
const saved = localStorage.getItem("mm_theme") ?? "dark";
document.documentElement.setAttribute("data-theme", saved);
createRoot(document.getElementById("root")!).render(<BrowserRouter><App /></BrowserRouter>);
