// ui-utils.js — P2.8 gen 2, Génération 2 (tâche 9, audit front 2026-12-02)
// Helpers DOM partagés : $(sel), $$(sel), esc(v). CHARGÉ EN PREMIER (après
// grid-i18n.js, avant ui-i18n.js et le reste) — tous les modules ui-*.js et
// app.js en ont besoin dès leur chargement (ex. $('#x').addEventListener).
// Vanilla JS, no build : top-level const = portée globale partagée.
const $=s=>document.querySelector(s), $$=s=>[...document.querySelectorAll(s)];
const esc=v=>(v??'').toString().replace(/[&<>"']/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));
