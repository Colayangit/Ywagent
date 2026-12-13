# load_dotenv.ps1 — 读取项目根 .env（单一配置入口；环境变量优先）
# 用法：在被 dot-source 后使用 $DotEnv 哈希表，或直接依赖已注入的环境变量。
# 幂等：重复 dot-source 不重复注入。

if (-not $DotEnv) {
    $script:DotEnv = @{}
    $envFile = Join-Path $PSScriptRoot "..\.env"
    if (Test-Path $envFile) {
        foreach ($line in Get-Content $envFile -Encoding UTF8) {
            $t = $line.Trim()
            if (-not $t -or $t.StartsWith("#")) { continue }
            $eq = $t.IndexOf("=")
            if ($eq -lt 1) { continue }
            $k = $t.Substring(0, $eq).Trim()
            $v = $t.Substring($eq + 1).Trim().Trim('"').Trim("'")
            $script:DotEnv[$k] = $v
            # 环境变量优先：进程里已有的不覆盖
            if (-not [System.Environment]::GetEnvironmentVariable($k, "Process")) {
                [System.Environment]::SetEnvironmentVariable($k, $v, "Process")
            }
        }
    }
}
