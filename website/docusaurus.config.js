// Каркас сайта документации. Сами страницы лежат в папке docs в корне репозитория.
// @ts-check

/** @type {import('@docusaurus/types').Config} */
const config = {
  title: 'Сервис мобильности — документация инициативы',
  tagline: 'Курс «Системный анализ»',
  url: process.env.SITE_URL || 'http://localhost',
  baseUrl: process.env.BASE_URL || '/',
  onBrokenLinks: 'throw',
  onBrokenMarkdownLinks: 'warn',
  i18n: { defaultLocale: 'ru', locales: ['ru'] },
  // Страницы — обычный Markdown, а не MDX: фигурные и угловые скобки в тексте не ломают сборку.
  markdown: { format: 'detect' },
  presets: [
    [
      'classic',
      /** @type {import('@docusaurus/preset-classic').Options} */
      ({
        docs: { path: '../docs', routeBasePath: '/', sidebarPath: './sidebars.js' },
        blog: false,
      }),
    ],
  ],
  themeConfig: {
    navbar: { title: 'Сервис мобильности' },
  },
};

module.exports = config;
