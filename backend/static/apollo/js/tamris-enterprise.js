/* TAMRIS enterprise look: small interface helpers.
 * Decoration only; every page works the same without this file.
 */
(function () {
    'use strict';

    // Top bar title: the part of <title> before " - TAMRIS"
    function setTitle() {
        var el = document.getElementById('tb-page-title');
        if (!el) return;
        var title = (document.title || '').split(' - ')[0].split(' | ')[0].trim();
        if (title) el.textContent = title;
    }

    // Highlight the menu link for the page you are on, and open its group
    function highlightMenu() {
        var menu = document.querySelector('.sidebar-wrapper .sidebar-menu');
        if (!menu) return;
        var here = window.location.pathname;
        var query = window.location.search;
        var best = null, bestScore = -1;
        menu.querySelectorAll('a[href]').forEach(function (a) {
            var href = a.getAttribute('href');
            if (!href || href.charAt(0) === '#' || href.indexOf('javascript:') === 0) return;
            var url;
            try { url = new URL(href, window.location.origin); } catch (e) { return; }
            if (url.origin !== window.location.origin) return;
            var path = url.pathname;
            var score = -1;
            if (path === here) {
                score = 1000 + path.length;
                if (url.search && url.search === query) score += 500;  // same page and same filter
                else if (url.search && query && url.search !== query) score -= 400;
            } else if (path.length > 1 && here.indexOf(path) === 0) {
                score = path.length;  // a page inside this section
            }
            if (score > bestScore) { bestScore = score; best = a; }
        });
        if (!best) return;
        var li = best.closest('li');
        var sub = best.closest('.treeview-menu');
        if (sub) {
            best.classList.add('current-sub');
            var parent = sub.closest('li.treeview');
            if (parent) { parent.classList.add('active', 'current-page'); }
        } else if (li) {
            li.classList.add('current-page');
        }
    }

    // Sign-in pages: show/hide password, and a busy state on submit
    function authHelpers() {
        document.querySelectorAll('.toggle-pass').forEach(function (btn) {
            btn.addEventListener('click', function () {
                var input = document.getElementById(btn.getAttribute('data-target'));
                if (!input) return;
                var show = input.type === 'password';
                input.type = show ? 'text' : 'password';
                btn.innerHTML = show ? '<i class="ri-eye-off-line"></i>' : '<i class="ri-eye-line"></i>';
                btn.setAttribute('aria-label', show ? 'Hide password' : 'Show password');
            });
        });
        document.querySelectorAll('form[data-busy]').forEach(function (form) {
            form.addEventListener('submit', function () {
                var btn = form.querySelector('button[type=submit]');
                if (!btn) return;
                setTimeout(function () {  // after the browser has read the form
                    btn.disabled = true;
                    btn.innerHTML = '<span class="spinner-border spinner-border-sm me-2" role="status"></span>' + form.getAttribute('data-busy');
                }, 0);
            });
        });
    }

    document.addEventListener('DOMContentLoaded', function () {
        setTitle();
        highlightMenu();
        authHelpers();
    });
})();
