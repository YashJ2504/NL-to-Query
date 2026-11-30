"use client";

import { Monitor, Moon, Sun } from "lucide-react";
import { useEffect, useState } from "react";

type ThemePref = "system" | "light" | "dark";
const KEY = "nlq.theme";
const ORDER: ThemePref[] = ["system", "light", "dark"];

function readPref(): ThemePref {
  try {
    const v = window.localStorage.getItem(KEY);
    return v === "light" || v === "dark" ? v : "system";
  } catch {
    return "system";
  }
}

function apply(pref: ThemePref) {
  let dark = pref === "dark";
  if (pref === "system") {
    try {
      dark = window.matchMedia("(prefers-color-scheme: dark)").matches;
    } catch {
      dark = false;
    }
  }
  document.documentElement.classList.toggle("dark", dark);
}

export function ThemeToggle() {
  // null until mounted, so we never override the pre-paint script with a guess.
  const [pref, setPref] = useState<ThemePref | null>(null);

  useEffect(() => {
    setPref(readPref());
  }, []);

  // Follow OS changes while in "system" mode.
  useEffect(() => {
    if (pref === null) return;
    apply(pref);
    if (pref !== "system") return;
    let mq: MediaQueryList;
    try {
      mq = window.matchMedia("(prefers-color-scheme: dark)");
    } catch {
      return;
    }
    const onChange = () => apply("system");
    mq.addEventListener("change", onChange);
    return () => mq.removeEventListener("change", onChange);
  }, [pref]);

  function cycle() {
    const next = ORDER[(ORDER.indexOf(pref ?? "system") + 1) % ORDER.length];
    setPref(next);
    try {
      if (next === "system") window.localStorage.removeItem(KEY);
      else window.localStorage.setItem(KEY, next);
    } catch {
      /* ignore */
    }
  }

  const Icon = pref === "dark" ? Moon : pref === "light" ? Sun : Monitor;
  const label = `Theme: ${pref ?? "system"} (click to change)`;
  return (
    <button
      type="button"
      onClick={cycle}
      title={label}
      aria-label={label}
      className="inline-flex size-9 items-center justify-center rounded-lg text-zinc-600 hover:bg-zinc-100 dark:text-zinc-300 dark:hover:bg-zinc-800"
    >
      <Icon aria-hidden className="size-4.5" />
    </button>
  );
}
