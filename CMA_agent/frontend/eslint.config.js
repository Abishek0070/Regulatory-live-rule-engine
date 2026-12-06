import ts from 'typescript-eslint';export default ts.config({files:['src/**/*.{ts,tsx}'],languageOptions:{parser:ts.parser},rules:{'no-debugger':'error','no-var':'error'}})
