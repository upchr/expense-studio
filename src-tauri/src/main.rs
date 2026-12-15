#![cfg_attr(not(debug_assertions), windows_subsystem = "windows")]

use serde::Serialize;
use std::fs;
use std::path::{Path, PathBuf};
use std::process::Command;
use std::time::{SystemTime, UNIX_EPOCH};

/// 内嵌的 Python 生成器（PyInstaller onefile），运行时释放到 %LOCALAPPDATA%\ExpenseStudio。
static GEN_EXE: &[u8] = include_bytes!("../../build/gen/itinerary_gen.exe");
const GEN_VERSION: &str = env!("CARGO_PKG_VERSION");

const B64: &[u8; 64] = b"ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz0123456789+/";

fn base64_encode(data: &[u8]) -> String {
    let mut out = String::with_capacity((data.len() + 2) / 3 * 4);
    for chunk in data.chunks(3) {
        let b0 = chunk[0] as u32;
        let b1 = if chunk.len() > 1 { chunk[1] as u32 } else { 0 };
        let b2 = if chunk.len() > 2 { chunk[2] as u32 } else { 0 };
        let n = (b0 << 16) | (b1 << 8) | b2;
        out.push(B64[((n >> 18) & 63) as usize] as char);
        out.push(B64[((n >> 12) & 63) as usize] as char);
        out.push(if chunk.len() > 1 { B64[((n >> 6) & 63) as usize] as char } else { '=' });
        out.push(if chunk.len() > 2 { B64[(n & 63) as usize] as char } else { '=' });
    }
    out
}

fn app_data_dir() -> PathBuf {
    if let Some(base) = std::env::var_os("LOCALAPPDATA") {
        PathBuf::from(base).join("ExpenseStudio")
    } else {
        std::env::temp_dir().join("ExpenseStudio")
    }
}

fn default_out_dir_path() -> PathBuf {
    let home = std::env::var_os("USERPROFILE")
        .map(PathBuf::from)
        .unwrap_or_else(|| std::env::temp_dir());
    home.join("Documents").join("报销零花钱")
}

fn ensure_gen_exe(dir: &Path) -> Result<PathBuf, String> {
    fs::create_dir_all(dir).map_err(|e| format!("创建运行目录失败: {e}"))?;
    let exe = dir.join("itinerary_gen.exe");
    let stamp = dir.join("gen.version");

    let same_version = fs::read_to_string(&stamp)
        .map(|s| s.trim() == GEN_VERSION)
        .unwrap_or(false);
    let same_size = fs::metadata(&exe)
        .map(|m| m.len() == GEN_EXE.len() as u64)
        .unwrap_or(false);

    if !(same_version && same_size) {
        let tmp = dir.join("itinerary_gen.exe.tmp");
        fs::write(&tmp, GEN_EXE).map_err(|e| format!("释放生成器失败: {e}"))?;
        if exe.exists() {
            let _ = fs::remove_file(&exe);
        }
        if let Err(e) = fs::rename(&tmp, &exe) {
            let _ = fs::remove_file(&tmp);
            fs::write(&exe, GEN_EXE).map_err(|e2| format!("释放生成器失败: {e} / {e2}"))?;
        }
        fs::write(&stamp, GEN_VERSION).map_err(|e| format!("写入版本标记失败: {e}"))?;
    }
    Ok(exe)
}

fn nanos() -> u128 {
    SystemTime::now()
        .duration_since(UNIX_EPOCH)
        .map(|d| d.as_nanos())
        .unwrap_or(0)
}

#[derive(Serialize)]
#[serde(rename_all = "camelCase")]
struct GenResult {
    pdf: String,
    png: String,
    name: String,
    png_data_url: String,
    bill_png: String,
    bill_png_data_url: String,
    bill_platform: String,
    bill_amount: String,
    bill_pay_time: String,
    zip: String,
}

fn generate_blocking(
    kind: String,
    data: serde_json::Value,
    out_dir: String,
    with_bill: bool,
    bill_base_time: String,
    with_zip: bool,
) -> Result<GenResult, String> {
    const KINDS: [&str; 4] = ["gaode", "didi", "bill_gaode", "bill_didi"];
    if !KINDS.contains(&kind.as_str()) {
        return Err(format!("未知模板类型: {kind}"));
    }
    let out_dir = out_dir.trim().to_string();
    if out_dir.is_empty() {
        return Err("输出目录不能为空".to_string());
    }
    let out_dir_path = PathBuf::from(&out_dir);
    fs::create_dir_all(&out_dir_path).map_err(|e| format!("无法创建输出目录: {e}"))?;

    let data_dir = app_data_dir();
    let gen_exe = ensure_gen_exe(&data_dir)?;
    let tmp_dir = data_dir.join("tmp");
    fs::create_dir_all(&tmp_dir).map_err(|e| format!("创建临时目录失败: {e}"))?;
    let stamp = nanos();
    let json_path = tmp_dir.join(format!("data-{stamp}.json"));
    let result_path = tmp_dir.join(format!("result-{stamp}.json"));
    let json_text = serde_json::to_string(&data).map_err(|e| format!("序列化数据失败: {e}"))?;
    fs::write(&json_path, json_text).map_err(|e| format!("写入临时数据失败: {e}"))?;

    let mut cmd = Command::new(&gen_exe);
    cmd.arg("--kind")
        .arg(&kind)
        .arg("--data")
        .arg(&json_path)
        .arg("--out-dir")
        .arg(&out_dir)
        .arg("--result-file")
        .arg(&result_path);
    if with_bill && (kind == "gaode" || kind == "didi") {
        cmd.arg("--with-bill");
        if !bill_base_time.trim().is_empty() {
            cmd.arg("--bill-base-time").arg(bill_base_time.trim());
        }
    }
    if with_zip && (kind == "gaode" || kind == "didi") {
        cmd.arg("--zip");
    }
    cmd.env("PYTHONIOENCODING", "utf-8").env("PYTHONUTF8", "1");
    #[cfg(windows)]
    {
        use std::os::windows::process::CommandExt;
        cmd.creation_flags(0x0800_0000); // CREATE_NO_WINDOW
    }
    let output = cmd.output().map_err(|e| format!("启动生成器失败: {e}"))?;
    let _ = fs::remove_file(&json_path);

    let stdout = String::from_utf8_lossy(&output.stdout);
    let stderr = String::from_utf8_lossy(&output.stderr);

    if !output.status.success() {
        let _ = fs::remove_file(&result_path);
        let msg = if !stderr.trim().is_empty() {
            stderr.trim().to_string()
        } else if !stdout.trim().is_empty() {
            stdout.trim().to_string()
        } else {
            format!("生成器退出码 {:?}", output.status.code())
        };
        return Err(msg);
    }

    let mut pdf = String::new();
    let mut png = String::new();
    let mut bill_png = String::new();
    let mut bill_platform = String::new();
    let mut bill_amount = String::new();
    let mut bill_pay_time = String::new();
    let mut zip = String::new();

    if let Ok(text) = fs::read_to_string(&result_path) {
        if let Ok(v) = serde_json::from_str::<serde_json::Value>(&text) {
            let get_str = |key: &str| {
                v.get(key)
                    .and_then(|x| x.as_str())
                    .unwrap_or("")
                    .to_string()
            };
            pdf = get_str("pdf");
            png = get_str("png");
            bill_png = get_str("bill_png");
            bill_platform = get_str("bill_platform");
            bill_amount = get_str("bill_amount");
            bill_pay_time = get_str("bill_pay_time");
            zip = get_str("zip");
        }
    }
    let _ = fs::remove_file(&result_path);
    if pdf.is_empty() && png.is_empty() {
        for line in stdout.lines() {
            let line = line.trim();
            if let Some(v) = line.strip_prefix("RESULT_PDF=") {
                pdf = v.trim().to_string();
            } else if let Some(v) = line.strip_prefix("RESULT_PNG=") {
                png = v.trim().to_string();
            } else if let Some(v) = line.strip_prefix("RESULT_BILL_PNG=") {
                bill_png = v.trim().to_string();
            } else if let Some(v) = line.strip_prefix("RESULT_BILL_PAY_TIME=") {
                bill_pay_time = v.trim().to_string();
            } else if let Some(v) = line.strip_prefix("RESULT_ZIP=") {
                zip = v.trim().to_string();
            }
        }
    }
    if png.is_empty() && pdf.is_empty() {
        return Err(format!("生成器未返回产物路径。输出: {}", stdout.trim()));
    }

    let png_bytes = if png.is_empty() {
        Vec::new()
    } else {
        fs::read(&png).map_err(|e| format!("读取预览图失败: {e}"))?
    };
    let bill_bytes = if bill_png.is_empty() || bill_png == png {
        png_bytes.clone()
    } else {
        fs::read(&bill_png).map_err(|e| format!("读取支付截图失败: {e}"))?
    };

    // ZIP 模式下删除散落文件，只留压缩包（预览已读入内存）。
    if !zip.is_empty() {
        for p in [&pdf, &png, &bill_png] {
            if !p.is_empty() && p.as_str() != zip.as_str() {
                let _ = fs::remove_file(p);
            }
        }
    }

    let name_src = if !zip.is_empty() {
        &zip
    } else if !pdf.is_empty() {
        &pdf
    } else {
        &png
    };
    let name = Path::new(name_src)
        .file_stem()
        .map(|s| s.to_string_lossy().to_string())
        .unwrap_or_else(|| "报销单".to_string());

    Ok(GenResult {
        pdf,
        png,
        name,
        png_data_url: if png_bytes.is_empty() {
            String::new()
        } else {
            format!("data:image/png;base64,{}", base64_encode(&png_bytes))
        },
        bill_png,
        bill_png_data_url: if bill_bytes.is_empty() {
            String::new()
        } else {
            format!("data:image/png;base64,{}", base64_encode(&bill_bytes))
        },
        bill_platform,
        bill_amount,
        bill_pay_time,
        zip,
    })
}

#[tauri::command]
async fn generate(
    kind: String,
    data: serde_json::Value,
    out_dir: String,
    with_bill: bool,
    bill_base_time: String,
    with_zip: bool,
) -> Result<GenResult, String> {
    tauri::async_runtime::spawn_blocking(move || {
        generate_blocking(kind, data, out_dir, with_bill, bill_base_time, with_zip)
    })
    .await
    .map_err(|e| format!("生成任务异常: {e}"))?
}

#[tauri::command]
fn default_output_dir() -> String {
    let dir = default_out_dir_path();
    let _ = fs::create_dir_all(&dir);
    dir.to_string_lossy().to_string()
}

#[tauri::command]
fn open_path(path: String) -> Result<(), String> {
    if !Path::new(&path).exists() {
        return Err(format!("文件不存在: {path}"));
    }
    Command::new("explorer")
        .arg(&path)
        .spawn()
        .map_err(|e| format!("打开文件失败: {e}"))?;
    Ok(())
}

#[tauri::command]
fn open_folder(path: String) -> Result<(), String> {
    let p = PathBuf::from(&path);
    let dir = if p.is_dir() {
        p
    } else {
        p.parent().map(Path::to_path_buf).unwrap_or(p)
    };
    if !dir.exists() {
        return Err(format!("目录不存在: {}", dir.display()));
    }
    Command::new("explorer")
        .arg(&dir)
        .spawn()
        .map_err(|e| format!("打开目录失败: {e}"))?;
    Ok(())
}

#[tauri::command]
fn open_url(url: String) -> Result<(), String> {
    if !url.starts_with("https://github.com/upchr/expense-studio") {
        return Err("不支持的链接".to_string());
    }
    let mut cmd = Command::new("cmd");
    cmd.args(["/C", "start", "", &url]);
    #[cfg(windows)]
    {
        use std::os::windows::process::CommandExt;
        cmd.creation_flags(0x0800_0000); // CREATE_NO_WINDOW
    }
    cmd.spawn().map_err(|e| format!("打开链接失败: {e}"))?;
    Ok(())
}

fn main() {
    tauri::Builder::default()
        .plugin(tauri_plugin_dialog::init())
        .invoke_handler(tauri::generate_handler![
            generate,
            default_output_dir,
            open_path,
            open_folder,
            open_url
        ])
        .run(tauri::generate_context!())
        .expect("error while running expense studio");
}
