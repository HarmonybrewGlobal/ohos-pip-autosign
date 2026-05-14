import os
import sys
import shutil
import subprocess
from functools import wraps


def _normalize_elf_for_ohos(file_path):
    """
    规范化 ELF 文件布局以兼容 OHOS 签名工具。

    原因：
    签名工具（binary-sign-tool）在重构程序头表（PHT）并插入 .codesign 节区时，
    未能严格遵守 ELF 内存映射的对齐约束。在 64KB 页面配置的系统中，若 PT_LOAD 段的
    文件偏移（Offset）与虚拟地址（Vaddr）在 64KB 边界上不同余，系统 Linker 将无法
    执行 mmap 映射，导致进程触发 Signal 11 (SIGSEGV) 崩溃。

    策略：
    1. 使用 strip 剔除调试符号，强制重构初始的程序头表。
    2. 动态获取所有需加载(Alloc)的节区，强制设定其对齐属性为 64KB。
    3. 补齐文件末尾，确保物理空间分布符合规格。
    """

    # 动态查找必要的 LLVM 工具
    required_tools = ["llvm-strip", "llvm-objcopy", "llvm-readelf"]
    missing_tools = [t for t in required_tools if shutil.which(t) is None]
    if missing_tools:
        raise EnvironmentError(f"Missing required LLVM tool(s): {', '.join(missing_tools)}")

    # 1. 符号表清洗：移除静态符号表，强制重构初始 PHT
    subprocess.run(["llvm-strip", "--strip-all", file_path], capture_output=True, check=True)

    # 2. 动态获取全量待分配节区：解析 ELF，找出所有具有 'A' (Allocatable) 标志的节区
    sections_to_align = []
    result = subprocess.run(["llvm-readelf", "-S", file_path], capture_output=True, text=True, check=True)
    for line in result.stdout.splitlines():
        parts = line.replace("[", " ").replace("]", " ").split()
        if len(parts) > 6:
            section_name = parts[1]
            if section_name.startswith(".") and "A" in line[line.find(section_name) + len(section_name) :]:
                sections_to_align.append(section_name)

    # 兜底：如果解析失败，至少对齐高危的核心动态链接节区
    if not sections_to_align:
        sections_to_align = [
            ".gnu.hash",
            ".dynsym",
            ".dynstr",
            ".rela.dyn",
            ".rela.plt",
            ".dynamic",
            ".text",
            ".data",
            ".bss",
        ]

    # 3. 执行全量 64KB 强制对齐
    align_cmd = ["llvm-objcopy"]
    for sec in sections_to_align:
        align_cmd.extend(["--set-section-alignment", f"{sec}=65536"])
    align_cmd.append(file_path)
    subprocess.run(align_cmd, capture_output=True, check=True)

    # 4. 文件末尾对齐：补齐文件大小至 64KB 整数倍
    file_size = os.path.getsize(file_path)
    aligned_size = (file_size + 65535) & ~65535
    if file_size != aligned_size:
        with open(file_path, "ab") as f:
            f.truncate(aligned_size)


def _perform_binary_sign(file_path):
    """
    调用系统工具对二进制文件进行签名，包含预先的规范化动作
    """
    target_abs_path = os.path.realpath(file_path)
    file_name = os.path.basename(target_abs_path)

    try:
        if not shutil.which("binary-sign-tool"):
            raise EnvironmentError("Core tool 'binary-sign-tool' not found in PATH")

        # 1. 如果存在旧的签名，就清除掉
        # 有时候签名工具对已有签名的文件重签名会失败，这么做可以避免重签名失败，增加健壮性
        subprocess.run(["llvm-strip", "--remove-section=.codesign", target_abs_path], capture_output=True, check=True)

        # 2. 预处理：由于签名工具不够健壮，先强行规范化 ELF
        _normalize_elf_for_ohos(target_abs_path)

        # 3. 执行 OHOS 标准签名
        cmd = ["binary-sign-tool", "sign", "-inFile", target_abs_path, "-outFile", target_abs_path, "-selfSign", "1"]
        subprocess.run(cmd, capture_output=True, check=True)

        print(f" [ohos-pip-autosign] ✅ SIGNED: {file_name}", file=sys.stderr)

    except EnvironmentError as e:
        # 统一处理所有工具缺失的情况
        print(f" [ohos-pip-autosign] ❌ FAILED: Environment issue for {file_name} -> {e}", file=sys.stderr)
    except subprocess.CalledProcessError as e:
        # 处理工具执行过程中的报错
        print(f" [ohos-pip-autosign] ❌ FAILED: Tool error on {file_name} (Exit {e.returncode})", file=sys.stderr)
    except Exception as e:
        # 未知异常
        print(f" [ohos-pip-autosign] ❌ FAILED: Unexpected error during {file_name}: {e}", file=sys.stderr)


def _scan_and_process_site_packages():
    """
    扫描 site-packages 下的所有 .so 文件并执行签名
    """
    import site

    sp_dirs = site.getsitepackages()
    if not sp_dirs:
        return

    # 1. 搜集阶段：搜集所有符合条件的物理路径
    candidate_paths = set()
    for root, _, files in os.walk(sp_dirs[0]):
        for filename in files:
            if not (filename.endswith(".so") or ".so." in filename):
                continue

            full_path = os.path.join(root, filename)
            phys_path = os.path.realpath(full_path)

            if phys_path in candidate_paths:
                continue

            # 快速 ELF 魔数校验
            try:
                with open(phys_path, "rb") as f:
                    if f.read(4) == b"\x7fELF":
                        candidate_paths.add(phys_path)
            except (IOError, PermissionError):
                continue

    # 2. 处理阶段
    for path in candidate_paths:
        _perform_binary_sign(path)


def inject_pip_hook():
    """
    拦截 pip 的安装命令入口
    """

    # 确定是否为 pip install 场景
    exec_name = os.path.basename(sys.argv[0])
    is_pip_cmd = "pip" in exec_name or (len(sys.argv) > 1 and sys.argv[1] == "pip")

    if not is_pip_cmd or "install" not in sys.argv:
        return

    try:
        from pip._internal.commands.install import InstallCommand

        original_run_method = InstallCommand.run

        @wraps(original_run_method)
        def patched_run_method(self, options, args):
            # 执行安装流程
            exit_code = original_run_method(self, options, args)

            # 安装成功后执行签名
            if exit_code == 0:
                print(f"\n [ohos-pip-autosign] Installation finished. Starting OHOS binary signing...", file=sys.stderr)
                _scan_and_process_site_packages()
                print(f" [ohos-pip-autosign] --- All tasks finished ---", file=sys.stderr)

            return exit_code

        # 动态替换类方法
        InstallCommand.run = patched_run_method

    except (ImportError, AttributeError):
        # 适配不同版本的 pip，如果无法 Hook 则静默退出
        pass


# 执行注入
inject_pip_hook()
