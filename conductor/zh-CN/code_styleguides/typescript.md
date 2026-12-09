# Google TypeScript 风格指南摘要

本文档总结了由 `gts` 工具强制执行的 Google TypeScript 风格指南核心规则与最佳实践。

## 1. 语言特性

-   **变量声明：** 始终使用 `const` 或 `let`，**禁止使用 `var`**；默认优先使用 `const`。
-   **模块系统：** 使用 ES6 模块（`import`/`export`），**禁止使用 `namespace`**。
-   **导出规范：** 使用具名导出（`export {MyClass};`），**避免使用默认导出（default exports）**。
-   **类（Classes）：**
    -   **不要使用 `#private` 私有字段**，请使用 TypeScript 的 `private` 访问修饰符。
    -   对于构造函数外不再重新赋值的属性，标记为 `readonly`。
    -   **不要显式书写 `public` 修饰符**（默认即为 public）；在合适处用 `private` 或 `protected` 限制可见性。
-   **函数：** 具名函数优先使用函数声明，匿名函数与回调函数使用箭头函数。
-   **字符串字面量：** 统一使用单引号（`'`）；插值与多行字符串使用模板字符串（`` ` ``）。
-   **相等判断：** 始终使用严格相等（`===`）与严格不等（`!==`）。
-   **类型断言：** **避免使用类型断言（`x as SomeType`）和非空断言（`y!`）**；如确需使用，必须写明充分理由。

## 2. 禁用特性

-   **`any` 类型：** **避免使用 `any`**，优先使用 `unknown` 或更精确的类型。
-   **包装对象：** 不要实例化 `String`、`Boolean` 或 `Number` 包装类。
-   **自动分号插入（ASI）：** 不要依赖 ASI，**每条语句末尾须显式添加分号**。
-   **`const enum`：** 禁止使用 `const enum`，请使用普通 `enum`。
-   **`eval()` 与 `Function(...string)`：** 严禁使用。

## 3. 命名规范

-   **`UpperCamelCase`（大驼峰）：** 用于类、接口、类型别名、枚举与装饰器。
-   **`lowerCamelCase`（小驼峰）：** 用于变量、参数、函数、方法与属性。
-   **`CONSTANT_CASE`（全大写下划线）：** 用于全局常量及枚举成员值。
-   **`_` 前缀/后缀：** **不要为标识符添加 `_` 前缀或后缀**（包括私有属性）。

## 4. 类型系统

-   **类型推断：** 简单明了的类型依赖编译器推断；复杂类型显式声明。
-   **`undefined` 与 `null`：** 两者均支持，但在项目内部保持一致。
-   **可选字段 vs `|undefined`：** 优先使用可选参数和可选属性（`?`），而非在类型上显式拼接 `|undefined`。
-   **`Array<T>` 类型：** 简单类型用 `T[]`，复杂的联合类型用 `Array<T>`（例如 `Array<string | number>`）。
-   **`{}` 类型：** **不要使用 `{}`**，优先使用 `unknown`、`Record<string, unknown>` 或 `object`。

## 5. 注释与文档

-   **JSDoc：** 文档注释使用 `/** JSDoc */`，实现细节注释使用 `//`。
-   **避免冗余：** **不要在 `@param` 或 `@return` 标签中重复声明类型**（例如 `/** @param {string} user */`），这在 TypeScript 中属于冗余信息。
-   **提供增量信息：** 注释必须补充代码之外的意图说明，而不仅仅是复述代码本身。

*来源：[Google TypeScript Style Guide](https://google.github.io/styleguide/tsguide.html)*
