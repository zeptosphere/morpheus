"""THEME-01 core palette library and extended semantic roles (application payloads)."""
from __future__ import annotations

PALETTES = {
    "themes/parchment": {
        "name": "Parchment",
        "description": "Warm editorial light theme for personal applications",
        "appearance": "light",
        "colors": {
            "background": "#F7F4ED", "surface": "#FFFDF8", "text": "#20304A",
            "primary": "#315B9E", "accent": "#995A13",
            "onPrimary": "#F7F4ED", "mutedText": "#526074", "border": "#D1D5DB",
            "controlBorder": "#667487", "focus": "#315B9E", "info": "#315B9E",
            "success": "#285F9D", "warning": "#89560C", "error": "#963D53",
        },
    },
    "themes/glacier": {
        "name": "Glacier",
        "description": "Cool, airy, precise light theme",
        "appearance": "light",
        "colors": {
            "background": "#EDF3F7", "surface": "#FFFFFF", "text": "#192F40",
            "primary": "#215C8D", "accent": "#846016",
            "onPrimary": "#EDF3F7", "mutedText": "#526074", "border": "#D1D5DB",
            "controlBorder": "#667487", "focus": "#215C8D", "info": "#215C8D",
            "success": "#285F9D", "warning": "#89560C", "error": "#963D53",
        },
    },
    "themes/midnight": {
        "name": "Midnight",
        "description": "Immersive, elegant, calm dark theme",
        "appearance": "dark",
        "colors": {
            "background": "#101B2D", "surface": "#1C2A40", "text": "#F2F5FA",
            "primary": "#9CBFFF", "accent": "#FFCA73",
            "onPrimary": "#101B2D", "mutedText": "#BAC5D5", "border": "#39485D",
            "controlBorder": "#8292A8", "focus": "#9CBFFF", "info": "#9CBFFF",
            "success": "#9CC5FF", "warning": "#FFCA73", "error": "#FF9DB0",
        },
    },
    "themes/graphite": {
        "name": "Graphite",
        "description": "Neutral, technical, sophisticated dark theme",
        "appearance": "dark",
        "colors": {
            "background": "#17191F", "surface": "#262930", "text": "#F1F1F2",
            "primary": "#B2A5FB", "accent": "#E8BB69",
            "onPrimary": "#17191F", "mutedText": "#BAC5D5", "border": "#39485D",
            "controlBorder": "#8292A8", "focus": "#B2A5FB", "info": "#B2A5FB",
            "success": "#9CC5FF", "warning": "#FFCA73", "error": "#FF9DB0",
        },
    },
    "themes/porcelain": {
        "name": "Porcelain",
        "description": "Light, contemporary, creative theme",
        "appearance": "light",
        "colors": {
            "background": "#F6F5F9", "surface": "#FFFFFF", "text": "#28243D",
            "primary": "#6652A3", "accent": "#986117",
            "onPrimary": "#F6F5F9", "mutedText": "#526074", "border": "#D1D5DB",
            "controlBorder": "#667487", "focus": "#6652A3", "info": "#6652A3",
            "success": "#285F9D", "warning": "#89560C", "error": "#963D53",
        },
    },
    "themes/ink-sand": {
        "name": "Ink & Sand",
        "description": "Natural, understated, exploratory theme",
        "appearance": "light",
        "colors": {
            "background": "#EDE6D9", "surface": "#FBF8F1", "text": "#292D35",
            "primary": "#3E5575", "accent": "#885715",
            "onPrimary": "#EDE6D9", "mutedText": "#526074", "border": "#D1D5DB",
            "controlBorder": "#667487", "focus": "#3E5575", "info": "#3E5575",
            "success": "#285F9D", "warning": "#89560C", "error": "#963D53",
        },
    },
}

SUGGESTED_DEFAULTS = {
    "horizon": "themes/parchment",
    "mail": "themes/midnight",
    "portfolio": "themes/glacier",
    "dashboard": "themes/graphite",
    "radar-explorer": "themes/graphite",
    "signal": "themes/parchment",
    "daily": "themes/parchment",
    "launchpad": "themes/parchment",
    "notes": "themes/porcelain",
    "map": "themes/porcelain",
    "edit": "themes/graphite",
    "shell": "themes/graphite",
    "inspire": "themes/parchment",
    "library": "themes/midnight",
    "activities": "themes/ink-sand",
    "laws": "themes/parchment",
    "iris": "themes/porcelain",
}
