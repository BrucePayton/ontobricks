/** Request-scoped interface translations. Domain values are never traversed. */
(function () {
    'use strict';

    const bootstrap = document.getElementById('obI18n');
    const config = bootstrap ? JSON.parse(bootstrap.textContent) : { locale: 'en', messages: {} };
    const messages = Object.freeze(config.messages);
    const languages = Object.freeze(config.languages || {});

    /** Interpolate named values as text. HTML callers must escape the result. */
    function t(message, values = {}) {
        const template = Object.prototype.hasOwnProperty.call(messages, message) ? messages[message] : message;
        return String(template).replace(/\{([a-zA-Z]\w*)\}/g, (match, name) => (
            Object.prototype.hasOwnProperty.call(values, name) ? String(values[name]) : match
        ));
    }

    function number(value, options = {}) {
        if (typeof value !== 'number' || !Number.isFinite(value)) return String(value ?? '');
        return new Intl.NumberFormat(config.locale, options).format(value);
    }

    function dateTime(value, options = {}) {
        if (value === null || value === undefined || value === '') return '';
        const date = new Date(value);
        if (Number.isNaN(date.getTime())) return String(value);
        const format = Object.keys(options).length ? options : {dateStyle: 'medium', timeStyle: 'short'};
        return new Intl.DateTimeFormat(config.locale, format).format(date);
    }

    function setLocale(locale) {
        if (!Object.prototype.hasOwnProperty.call(languages, locale)) return false;
        const secure = window.location.protocol === 'https:' ? '; Secure' : '';
        document.cookie = `${config.cookie}=${locale}; Path=/; Max-Age=31536000; SameSite=Lax${secure}`;
        return document.cookie.split(';').some((cookie) => cookie.trim() === `${config.cookie}=${locale}`);
    }

    window.OB = window.OB || {};
    window.OB.i18n = Object.freeze({ locale: config.locale, t, number, dateTime, setLocale });

    document.addEventListener('DOMContentLoaded', () => {
        const form = document.getElementById('languagePreferenceForm');
        if (!form) return;
        form.addEventListener('submit', (event) => {
            event.preventDefault();
            const locale = document.getElementById('interfaceLocale').value;
            if (setLocale(locale)) {
                window.location.reload();
            } else {
                document.getElementById('languagePreferenceStatus').textContent = t(
                    'Unable to save the language preference. Please enable cookies for this site.'
                );
            }
        });
    });
})();
