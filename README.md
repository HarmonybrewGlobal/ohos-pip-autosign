# ohos-pip-autosign

**ohos-pip-autosign** 是一款专为鸿蒙 PC 打造的 Python 增强工具。它解决了在鸿蒙 PC 上安装带有 C 扩展的三方库（如 `numpy`, `pandas`）后，因二进制文件（`.so`）未签名而导致无法加载的痛点。

> **注意**：本工具需搭配 [Harmonybrew](https://atomgit.com/Harmonybrew) 软件仓库中的 Python 运行时使用。

## 🛠️ 工作原理

本工具通过在 Python 虚拟环境的 `site-packages` 中注入一个轻量级的安装钩子（Hook）。在每次执行 `pip install` 成功后，钩子会自动扫描二进制文件，并动态调用系统中的 `binary-sign-tool` 完成自动签名，确保库能够被 Python 解释器合法加载。

## 📦 如何安装

用 Homebrew 包管理器安装 Python 运行时和本工具：
```sh
brew install python ohos-pip-autosign
```

## 🚀 快速上手

### 1. 激活虚拟环境

Homebrew 里面的 Python 遵循 PEP 668 提案，默认情况下需要先激活虚拟环境才可以安装三方库：

```sh
python3 -m venv .venv
source .venv/bin/activate
```

### 2. 激活自动签名 (Activate)
执行激活命令：
```bash
ohos-pip-autosign activate
```
> **说明**：该命令会将钩子注入当前 venv。每个新的虚拟环境仅需激活一次。

### 3. 安装三方库
现在您可以正常使用 `pip` 安装任何库，签名流程会在安装完成后自动触发：
```bash
pip install numpy
```
**输出示例：**
```text
 [ohos-pip-autosign] Installation finished. Starting OHOS binary signing...
 [ohos-pip-autosign] ✅ SIGNED: libscipy_openblas64_-fe94b9c2.so
 [ohos-pip-autosign] ✅ SIGNED: _simd.cpython-314-aarch64-linux-musl.so
 [ohos-pip-autosign] ✅ SIGNED: _struct_ufunc_tests.cpython-314-aarch64-linux-musl.so
 [ohos-pip-autosign] ✅ SIGNED: libgcc_s-2d945d6c-767fb991.so.1
```

### 4. 查看当前状态 (Status)
检查当前虚拟环境的钩子注入状态以及系统签名工具的可用性：
```bash
ohos-pip-autosign status
```

### 5. 移除钩子 (Deactivate)
如果需要取消该虚拟环境的自动签名功能，执行：
```bash
ohos-pip-autosign deactivate
```

## ⚠️ 注意事项

* **依赖说明**：本工具依赖 `binary-sign-tool` 及 LLVM 工具链。通过 Homebrew 安装时，会自动引入 `ohos-sdk` 级联依赖以满足工具链需求。
* **重签名机制**：为确保 100% 覆盖，每次执行 `pip install` 都会对当前虚拟环境进行全量扫描。已签名的 `.so` 文件可能会被重复签名，但这不会产生任何副作用。
* **环境隔离**：钩子仅注入在当前 `venv` 内部。删除虚拟环境文件夹即可完全移除相关逻辑，实现零系统污染。
