/* portal_menu.js — recuerda el menú lateral plegado antes de pintar (sin parpadeo). Va aparte para cumplir la CSP (sin scripts en línea). */
try { if (localStorage.getItem('portal-menu') === '1') document.documentElement.setAttribute('data-menu', 'plegado'); } catch (e) { /* sin almacenamiento */ }
