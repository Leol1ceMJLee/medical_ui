# 病人数据备份和云端同步指南

## 功能概述

病历管理系统现已支持完整的数据备份和云端同步功能（云端同步部分为 TODO）。

## 功能特性

### 1. 📊 导出数据

将所有病人信息导出为 JSON 格式的备份文件。

**使用方法：**
1. 点击工具栏的 "📊 导出数据" 按钮（快捷键：Ctrl+E）
2. 系统会自动生成备份文件并保存到 `backups/` 目录
3. 文件名格式：`backup_YYYYMMDD_HHMMSS.json`

**导出内容包括：**
- 所有病人的基本信息（姓名、性别、出生日期等）
- 病历信息（主诉、诊断、治疗方案等）
- 医学影像信息（文件路径、类型、描述等）

**备份文件格式：**
```json
{
  "export_time": "2026-03-04T10:30:00",
  "version": "1.0",
  "total_patients": 10,
  "patients": [
    {
      "uid": "abc123...",
      "name": "张三",
      "gender": "男",
      "dob": "1980-01-01",
      ...
      "images": [...]
    }
  ]
}
```

### 2. 📂 导入数据

从备份文件恢复病人数据。

**使用方法：**
1. 点击工具栏的 "📂 导入数据" 按钮（快捷键：Ctrl+I）
2. 选择要导入的 JSON 备份文件
3. 选择导入模式：
   - **Yes（覆盖）**：覆盖已存在的同 UID 病人数据
   - **No（跳过）**：保留已存在的病人，仅导入新病人
   - **Cancel（取消）**：取消导入操作
4. 导入完成后会显示成功/跳过的病人数量

**注意事项：**
- 导入基于病人的 UID 进行匹配
- 医学影像文件需要单独处理（当前版本不自动复制影像文件）

### 3. ☁️ 云端同步（TODO）

云端同步功能已预留接口，但尚未实现。

**待实现功能：**
1. 将本地数据上传到云端服务器
2. 从云端下载最新备份
3. 多设备之间自动同步
4. 增量同步以节省带宽

**实现步骤（开发者参考）：**

编辑 `backup.py` 中的 `CloudSyncAPI` 类：

```python
# 1. 配置 API 地址和密钥
cloud_api = CloudSyncAPI(
    api_url="https://your-api-server.com",
    api_key="your-api-key"
)
cloud_api.enabled = True

# 2. 实现 upload_backup 方法
def upload_backup(self, data: Dict[str, Any]) -> bool:
    import requests
    response = requests.post(
        f"{self.api_url}/backup/upload",
        headers={"Authorization": f"Bearer {self.api_key}"},
        json=data
    )
    return response.status_code == 200

# 3. 实现 download_backup 方法
def download_backup(self, backup_id: str = None) -> Dict[str, Any]:
    import requests
    url = f"{self.api_url}/backup/download"
    if backup_id:
        url += f"/{backup_id}"
    response = requests.get(
        url,
        headers={"Authorization": f"Bearer {self.api_key}"}
    )
    if response.status_code == 200:
        return response.json()
    return None
```

**API 接口规范（参考）：**

- `POST /backup/upload` - 上传备份
  - Headers: `Authorization: Bearer {api_key}`
  - Body: JSON 格式的备份数据
  - Response: `{"success": true, "backup_id": "..."}`

- `GET /backup/download/{backup_id}` - 下载指定备份
  - Headers: `Authorization: Bearer {api_key}`
  - Response: 备份数据 JSON

- `GET /backup/list` - 列出所有备份
  - Headers: `Authorization: Bearer {api_key}`
  - Response: `[{"id": "...", "time": "...", "patients": 10}, ...]`

## 数据安全

### 备份文件管理
- 所有备份文件保存在 `backups/` 目录
- 建议定期将备份文件复制到外部存储设备
- 备份文件包含敏感医疗信息，请妥善保管

### 操作日志
所有导出、导入、同步操作都会记录到操作日志中：
- 点击 "📋 操作日志" 查看历史记录
- 日志文件位置：`logs/patients.log`

## 最佳实践

### 定期备份
建议每天或每周定期备份数据：
1. 每天结束工作前导出一次数据
2. 每周将备份文件复制到外部存储
3. 保留至少 3 个历史备份版本

### 灾难恢复
如果数据库文件损坏或丢失：
1. 重新安装系统（运行 `python app.py` 会自动创建新数据库）
2. 使用最新的备份文件导入数据
3. 检查导入结果，确认数据完整性

### 迁移到新系统
将数据迁移到新电脑：
1. 在旧电脑上导出数据
2. 复制 `backups/` 目录到新电脑
3. 复制 `medical_images/` 目录到新电脑（如果有影像文件）
4. 在新电脑上安装系统并导入数据

## 故障排除

### 导出失败
- 检查 `backups/` 目录是否存在且有写入权限
- 检查磁盘空间是否充足

### 导入失败
- 确认备份文件格式正确（有效的 JSON）
- 检查备份文件版本是否兼容
- 查看错误提示了解具体原因

### 云端同步无法使用
当前版本云端同步功能尚未实现，点击按钮会显示 TODO 提示。如需实现此功能，请参考上述开发者指南。

## 技术支持

如有问题，请检查：
1. 操作日志（`logs/patients.log`）
2. 备份文件内容是否完整
3. 系统错误提示信息

需要开发云端同步功能？请联系开发团队或参考 `backup.py` 中的详细注释。
