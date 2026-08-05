import js from '@eslint/js'
import vue from 'eslint-plugin-vue'
import globals from 'globals'

// Flat config（ESLint 9+）
// 项目使用 Vue 3 + Vite + Vitest，不引入 Prettier 避免格式与 ruff format 割裂
export default [
  // 基础 JS 规则
  js.configs.recommended,

  // Vue 单文件组件
  ...vue.configs['flat/recommended'],

  // 全局忽略
  {
    ignores: ['dist/**', 'node_modules/**', '*.config.js'],
  },

  // 主配置：JS + Vue
  {
    files: ['src/**/*.{js,vue}', 'src/tests/**/*.js'],
    languageOptions: {
      ecmaVersion: 'latest',
      sourceType: 'module',
      globals: {
        ...globals.browser,
        ...globals.node,
      },
    },
    rules: {
      // ── 与项目约定一致的规则 ──────────────────────────────
      'no-console': ['warn', { allow: ['warn', 'error'] }],
      'no-unused-vars': ['warn', { argsIgnorePattern: '^_', caughtErrors: 'none' }],

      // Vue 特定：与 JS 一致，unused-vars 也降为 warning
      'vue/multi-word-component-names': 'off',  // 允许 Home/Task 等单词组件名
      'vue/no-v-html': 'off',  // 项目用 dompurify 自行清洗，详见 PagesView.vue / FilesView.vue
      'vue/require-default-prop': 'off',  // Props 可选值多，强制默认值反而噪音
      'vue/no-unused-vars': 'warn',

      // 纯格式类规则：全部关闭，留待后续 eslint --fix 统一处理（与 ruff format 推迟同理）
      'vue/attributes-order': 'off',
      'vue/html-self-closing': 'off',
      'vue/max-attributes-per-line': 'off',
      'vue/singleline-html-element-content-newline': 'off',
      'vue/html-indent': 'off',
      'vue/html-closing-bracket-newline': 'off',
      'vue/max-len': 'off',
    },
  },
]
