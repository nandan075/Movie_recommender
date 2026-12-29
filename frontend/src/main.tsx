import { createRoot } from "react-dom/client";
import { BrowserRouter, Routes, Route } from "react-router-dom";
import { Site } from "./cinema/Site";
import { App } from "./App";
import "./styles.css";
createRoot(document.getElementById("root")!).render(
  <BrowserRouter>
    <Routes>
      <Route path="/preview" element={<App />} />
      <Route path="*" element={<Site />} />
    </Routes>
  </BrowserRouter>,
);
