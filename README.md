# 使用 GitOps 製作自己的 Kubernetes 服務平台

- 姓名：許紀帆
- 學號：415570494
- 目前進度：平台層（Argo CD、Traefik、Sealed Secrets）已在 Git 中定義完成，等待主機安裝與驗收。

## 專案目標

在專用、持續開機的 Arch Linux 主機上執行單節點 K3s，透過 Argo CD 將 Git 中的宣告式設定同步到叢集。平台預計承載個人網頁、Discord Bot 與 MCP Server，並保留擴充其他服務的空間。

各服務專案負責原始碼、建置與發佈映像檔；本儲存庫管理部署設定、共用平台元件與維運文件。個人網頁預計呈現專案介紹、架構、驗收結果與維運紀錄。

## 目前狀態

平台層已在 Git 中定義完成：K3s `v1.35.9+k3s1` 主機範本、Argo CD `v3.5.6` bootstrap 來源（`bootstrap/argocd/`）、根 Application（`bootstrap/root-app.yaml`），以及 Traefik 與 Sealed Secrets 兩個子 Application。尚未在主機上安裝或驗證，也還沒有註冊任何服務。詳見 [平台定義檢查紀錄](docs/verification/2026-11-09-platform.md)。

以下架構與目錄描述實作方向，不代表元件已安裝。是否完成以實際驗收紀錄為準；相關選項依 [AGENTS.md 的未決策事項](AGENTS.md#open-decisions) 決定。

## 平台架構

```text
開發機或 CI ──建置──→ 映像檔 registry ──拉取──→ K3s containerd

Git main ──→ Argo CD root Application
                    └─ applications/ 中的子 Applications
                         ├─ Traefik
                         ├─ Sealed Secrets
                         └─ 個人網頁 / Discord Bot / MCP Server

LAN 用戶端 ──→ 主機 80 / 443 ──→ ServiceLB ──→ Traefik ──→ Service / Pod
網際網路 ──→（Cloudflare Tunnel，只轉送 wowkfccc.link）──→ Traefik ──→ web
管理介面（Argo CD UI 等）──→ 只用 kubectl port-forward
```

| 層級 | 技術與責任 |
| --- | --- |
| 主機與叢集 | Arch Linux、systemd、單節點 K3s；使用內建 containerd 與 SQLite |
| GitOps | Argo CD app-of-apps；根 Application 追蹤 `applications/`，子 Application 各自管理一個元件或服務 |
| 設定管理 | 自有 manifests 使用 Kustomize；第三方 Helm chart 使用 multi-source Application，固定 chart 版本並從 Git 讀取 values |
| 服務入口 | 停用 K3s 內建 Traefik，由 Argo CD 安裝 upstream chart；ServiceLB 暴露主機 80、443 埠 |
| 秘密管理 | Git 保存 SealedSecret 密文；controller 在叢集內建立 Secret |
| 監控 | 預計導入 Prometheus 與 Grafana；安裝方式、保留期間與告警範圍待決定 |
| 安全驗證 | 預計導入 Trivy；NetworkPolicy 是否採用及規則內容待決定 |

單節點平台在主機重啟、K3s 重啟或故障時會中斷服務。Git 可重建宣告式資源，持久化資料仍需要獨立的備份與還原程序。

## 實作順序與驗收

所有階段目前均待實作或驗證。詳細標準見 [里程碑驗收條件](docs/definition-of-done.md)。

| 階段 | 工作 | 主要驗收依據 |
| --- | --- | --- |
| 1：主機與叢集 | 準備穩定 LAN 位址、固定 K3s 版本與主機設定，停用內建 Traefik | 重開機後 K3s 自動啟動、節點回到 `Ready`，測試 workload 恢復 |
| 2：GitOps 與平台基礎 | 安裝 Argo CD、設定 Git 存取與 Application health check，建立根與子 Applications，部署 Traefik、Sealed Secrets | 依選定策略同步至預期 Git revision；Git revert 可回復；驗證 LAN 路由與秘密解封 |
| 3：服務上線 | 依序部署個人網頁、Discord Bot 與 MCP Server | 網頁可開啟、Bot 指令可用、MCP 客戶端可呼叫一項工具；服務可獨立同步與回復 |
| 4：自動驗證與監控 | 基本 GitOps 流程穩定後，將離線檢查加入選定的 CI，再導入 Trivy 與監控 | manifests 通過渲染與 schema 驗證；掃描符合選定政策；Grafana 顯示叢集與服務指標 |
| 5：隔離與復原驗證 | 評估 NetworkPolicy，完成備份與還原演練 | 若採用隔離規則，允許與拒絕流量皆符合預期；異機備份能還原必要狀態與資料 |

備份不以階段 5 為開始時間：任何需要長期保存資料的服務上線前，都必須先有異機備份並完成還原測試。需要秘密的服務上線前，必須先驗證 Sealed Secrets。

## 儲存庫導覽

| 路徑 | 用途 | 狀態 |
| --- | --- | --- |
| [AGENTS.md](AGENTS.md) | 開發規範、所有權、命名、同步順序與未決策事項 | 已建立 |
| [CLAUDE.md](CLAUDE.md) | 引用共用代理規範 | 已建立 |
| [docs/definition-of-done.md](docs/definition-of-done.md) | 里程碑驗收標準 | 已建立 |
| [docs/host-maintenance.md](docs/host-maintenance.md) | 主機更新、備份與復原原則 | 已建立；操作細節隨實作補齊 |
| [bootstrap/](bootstrap/README.md) | 主機與工具版本、安裝程序、Argo CD 安裝來源與根 Application | 已完成；待主機安裝 |
| `bootstrap/k3s/` | 固定版本 `VERSION`、無憑證的 K3s 與 registry 範本 | 已建立；主機驗證待執行 |
| [applications/](applications/README.md) | 每個元件或服務的子 Application | 已註冊 Traefik、Sealed Secrets |
| [platform/traefik/](platform/traefik/README.md) | Traefik Helm values 與 namespace | 已完成；未渲染或安裝 |
| [platform/sealed-secrets/](platform/sealed-secrets/README.md) | Sealed Secrets Helm values | 已完成；未渲染或安裝 |
| [components/hostnames/](components/hostnames/README.md) | 所有 Ingress hostname 集中設定 | 已建立；網域待定 |
| [apps/](apps/README.md) | 個別服務部署設定 | `web`（個人網頁，wowkfccc.link）、`cloudflared`（Cloudflare Tunnel）；`mcp`（僅區網）仍為草稿 |
| [docs/templates/](docs/templates/README.md) | 不會自動部署的服務與 Application 範本 | 已建立 |
| [scripts/](scripts/README.md) | 本機結構檢查與渲染／schema 驗證入口 | 已建立並附回歸測試 |

單一環境不使用 base/overlays。Application manifests 統一放在 `applications/`，避免根與子 Applications 管理同一物件。命名與配置規則見 [Conventions](AGENTS.md#conventions)。

## 開發與變更流程

1. 閱讀 [AGENTS.md](AGENTS.md) 與相關操作文件。若工作依賴未決策事項，先完成選擇並更新規範。
2. 直接在 `main` 修改單一服務或元件的設定。固定 K3s、chart 與映像檔版本，不使用 `latest` 或浮動版本。
3. 執行 YAML 檢查，以 `kubectl kustomize` 或 `helm template` 渲染，再以 `kubeconform` 驗證。工具狀態與版本記錄於 `bootstrap/README.md`。
4. 有目標叢集與必要 CRDs 時，先確認 kubectl context，再執行 server dry-run。記錄實際執行、略過及需要補做的驗證。
5. 檢查差異與刪除影響，再依 Conventional Commits 提交。推送 `main` 可能觸發部署，推送前必須完成受影響路徑的渲染檢查。
6. 同步後確認 Application 的 Git revision、`Synced`、`Healthy` 與服務行為。回復部署使用 `git revert`，並重新驗證同步與服務結果。

代理不得自行 commit 或 push。所有 Application 採自動同步並啟用 `selfHeal`，但不啟用 `prune`：推送 `main` 會自動部署，從 Git 移除的資源則需另外經同意後手動刪除。

### 離線檢查

根目錄 `.yamllint` 提供 YAML 共用規則。安裝工具後執行：

```sh
python3 scripts/validate.py
python3 -m unittest discover -s tests -v
python3 scripts/validate.py --render
```

第一個命令只檢查結構；`--render` 才要求 yamllint、相關渲染工具及 kubeconform，缺工具會失敗。需要 Python 3.9+ 與 PyYAML；工具與限制見 [驗證說明](scripts/README.md)。

新增部署設定後，依 [完整離線檢查說明](AGENTS.md#offline-checks) 執行渲染與 schema 驗證，使用 `bootstrap/k3s/VERSION` 對應的 Kubernetes 版本，以及 Application 固定的 chart 版本。尚無 manifests 時，沒有部署資源可供渲染；YAML lint 通過也不代表部署已驗證。

## 維運與秘密管理

- Argo CD 管理的資源透過 Git 修改。主機設定、K3s 升級、重啟與手動 bootstrap 依維護程序執行，代理操作前必須取得同意。
- Registry 憑證只放在主機 `/etc/rancher/k3s/registries.yaml`；Git 只保存無憑證範本，workload 不使用 `imagePullSecrets`。
- Discord Bot Token 等秘密以目標叢集公開憑證封裝為 SealedSecret。明文、base64 Secret、私鑰、token 與含憑證 kubeconfig 不得進入 Git 或操作紀錄。
- Strict scope 將密文綁定 Secret 名稱與 namespace，變更任一項都需要重新封裝。
- 持久化資料與 sealing keys 備份存放在受控的異機位置；透過資源狀態與 workload 行為驗證秘密，避免輸出秘密內容。

更新與復原工作先閱讀 [主機維護文件](docs/host-maintenance.md)。`.gitignore` 只能降低誤加入本機檔案的機會，每次提交仍需檢查內容。

## 下一步

下一步：

1. 在開發機安裝 yamllint、kubectl、Helm、kubeconform，執行 `python3 scripts/validate.py --render` 完成離線渲染與 schema 驗證。
2. 設定 Git remote 並推送到 `https://github.com/Charlene-HSU/gitops-kubernetes-platform.git`。
3. 依 [bootstrap 程序](bootstrap/README.md) 在 Arch 主機安裝 K3s 與 Argo CD，設定唯讀 Git 憑證，套用根 Application。
4. 提供個人網頁、Discord Bot、MCP Server 的部署契約（映像檔、埠、健康檢查、設定與 Secret 名稱），再逐一上線。

外部存取、CI、監控與掃描政策在各自實作前決定；完整清單以 [AGENTS.md](AGENTS.md#open-decisions) 為準。

完整操作文件見 [文件索引](docs/README.md)。`.example` 檔案含待填資訊，不能直接註冊或部署。
