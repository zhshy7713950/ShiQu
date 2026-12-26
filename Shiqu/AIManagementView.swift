import SwiftUI

struct AISettingsModel: Decodable {
  let enabled: Bool
  let paid_enabled: Bool
  let background_paused: Bool?
  let monthly_budget_micro_yuan: Int
  let monthly_budget_yuan: String?
  let daily_request_limit: Int?
  let daily_token_limit: Int?
  let alert_threshold_pct: Int
}

struct AIMonthUsage: Decodable {
  let month_key: String
  let settled_micro_yuan: Int
  let reserved_micro_yuan: Int
  let pending_micro_yuan: Int
  let committed_micro_yuan: Int
  let pending_count: Int
  let total_tokens: Int
}

struct AIDayUsage: Decodable {
  let day_key: String
  let requests: Int
  let tokens: Int
}

struct AISecretMaterial: Decodable {
  let available: Bool
  let ready_keys: Int
  let unreadable_keys: Int
  let missing_keys: Int
}

struct AINextModel: Decodable {
  let binding_id: Int
  let provider_name: String
  let key_name: String
  let model_id: String
  let pricing_tier: String
}

struct AIAlertItem: Decodable, Identifiable {
  let id: Int
  let month_key: String
  let alert_type: String
  let message: String
  let created_at: Int
  let acknowledged_at: Int?
}

struct AIKeyItem: Decodable, Identifiable {
  let id: Int
  let provider_id: Int
  let name: String
  let quota_group: String
  let enabled: Bool
  let priority: Int
  let has_secret: Bool
  let secret_fingerprint: String
  let secret_status: String
  let key_version: Int
  let health_state: String?
  let cooldown_remaining_sec: Int?
  let reason_message: String?
  let today_requests: Int?
  let today_tokens: Int?
}

struct AIModelItem: Decodable, Identifiable {
  let id: Int
  let provider_id: Int
  let model_id: String
  let display_name: String
  let is_endpoint: Bool
  let pricing_tier: String
  let input_price_micro_per_1k: Int?
  let output_price_micro_per_1k: Int?
  let enabled: Bool
  let priority: Int
}

struct AIBindingItem: Decodable, Identifiable {
  let id: Int
  let key_id: Int
  let model_row_id: Int
  let key_name: String
  let model_code: String
  let pricing_tier: String
  let is_endpoint: Bool
  let enabled: Bool
  let priority: Int
  let health_state: String?
  let cooldown_remaining_sec: Int?
  let reason_message: String?
  let today_requests: Int?
  let today_tokens: Int?
}

struct AIProviderItem: Decodable, Identifiable {
  let id: Int
  let name: String
  let kind: String
  let base_url: String
  let enabled: Bool
  let priority: Int
  let balance_status: String?
  let supports_balance_query: Bool?
  let health_state: String?
  let cooldown_remaining_sec: Int?
  let reason_message: String?
  let keys: [AIKeyItem]
  let models: [AIModelItem]
  let bindings: [AIBindingItem]
}

struct AIOverview: Decodable {
  let settings: AISettingsModel
  let month: AIMonthUsage
  let day: AIDayUsage
  let secret_material: AISecretMaterial
  let next_model: AINextModel?
  let free_exhausted: Bool?
  let all_cooling_down: Bool?
  let alerts: [AIAlertItem]
  let providers: [AIProviderItem]
  let recent_switches: [AIRoutingEventItem]?
  let jobs_summary: AIJobsSummary?
  let health: [AIHealthItem]?
}

struct AILedgerItem: Decodable, Identifiable {
  let id: Int
  let request_id: String
  let post_id: Int?
  let task_type: String
  let model_id: String
  let pricing_tier: String
  let status: String
  let day_key: String
  let month_key: String
  let reserved_micro_yuan: Int
  let actual_micro_yuan: Int?
  let input_tokens: Int
  let output_tokens: Int
  let reasoning_tokens: Int
  let error_code: String
  let note: String
  let created_at: Int
}

struct AILedgerResponse: Decodable {
  let items: [AILedgerItem]
  let month: AIMonthUsage
  let day: AIDayUsage
}

private func formatMicroYuan(_ micro: Int?) -> String {
  guard let micro else { return "—" }
  let yuan = Double(micro) / 1_000_000.0
  return String(format: "¥%.4f", yuan)
}

private func kindLabel(_ kind: String) -> String {
  switch kind {
  case "volcengine": return "火山引擎"
  case "zhipu": return "智谱 GLM"
  case "sensetime": return "商汤日日新"
  default: return "OpenAI 兼容"
  }
}

private func tierLabel(_ tier: String) -> String {
  switch tier {
  case "free_verified": return "已核实免费"
  case "paid": return "付费"
  case "grant": return "赠金（非免费）"
  default: return "价格未知"
  }
}

private struct ProbeFeedback {
  let ok: Bool
  let message: String
}

private struct ProbeResponse: Decodable {
  let ok: Bool
  let reply: String?
}

struct AIManagementView: View {
  let reader: Reader
  @State private var overview: AIOverview?
  @State private var errorText = ""
  @State private var showingAddProvider = false
  @State private var budgetInput = "10"
  @State private var dailyReqInput = ""
  @State private var dailyTokInput = ""
  @State private var busy = false
  @State private var confirmEnablePaid = false

  func reload() async {
    do {
      let ov: AIOverview = try await reader.load("/v1/ai/overview")
      overview = ov
      budgetInput = ov.settings.monthly_budget_yuan ?? "10"
      dailyReqInput = ov.settings.daily_request_limit.map(String.init) ?? ""
      dailyTokInput = ov.settings.daily_token_limit.map(String.init) ?? ""
      errorText = ""
    } catch {
      errorText = Session.describeNetworkError(error)
    }
  }

  private func patchSettings(_ body: [String: Any]) async {
    busy = true
    defer { busy = false }
    do {
      let data = try JSONSerialization.data(withJSONObject: body)
      _ = try await reader.data("/v1/ai/settings", method: "PUT", body: data)
      await reload()
    } catch {
      errorText = Session.describeNetworkError(error)
    }
  }

  var body: some View {
    List {
      if !errorText.isEmpty {
        Section {
          Text(errorText).foregroundStyle(.red).font(.footnote)
        }
      }

      if let ov = overview {
        if !ov.secret_material.available && ov.secret_material.unreadable_keys > 0 {
          Section {
            Label("缺少解密材料，已禁用模型调用；文章与旧结果仍可读，请重新录入密钥。", systemImage: "key.slash")
              .font(.footnote)
              .foregroundStyle(.orange)
          }
        }

        ForEach(ov.alerts.filter { $0.acknowledged_at == nil }) { alert in
          Section {
            HStack {
              Label(alert.message, systemImage: "exclamationmark.triangle.fill")
                .font(.footnote)
                .foregroundStyle(.orange)
              Spacer()
              Button("知道了") {
                Task {
                  _ = try? await reader.data("/v1/ai/alerts/\(alert.id)/ack", method: "POST")
                  await reload()
                }
              }
              .buttonStyle(.borderless)
              .font(.caption.bold())
            }
          }
        }

        Section("本月概览（\(ov.month.month_key)）") {
          VStack(alignment: .leading, spacing: 6) {
            Text("已占用 \(formatMicroYuan(ov.month.committed_micro_yuan)) / 预算 ¥\(ov.settings.monthly_budget_yuan ?? "10")")
              .font(.headline)
            Text("实付 \(formatMicroYuan(ov.month.settled_micro_yuan)) · 预留 \(formatMicroYuan(ov.month.reserved_micro_yuan)) · 待核账 \(formatMicroYuan(ov.month.pending_micro_yuan))（\(ov.month.pending_count) 笔）")
              .font(.caption)
              .foregroundStyle(.secondary)
            Text("今日：\(ov.day.requests) / \(ov.settings.daily_request_limit.map(String.init) ?? "不限") 次 · \(ov.day.tokens) / \(ov.settings.daily_token_limit.map(String.init) ?? "不限") Tokens")
              .font(.caption)
              .foregroundStyle(.secondary)
            if let abnormalCount = ov.health?.filter({ $0.state != "healthy" }).count, abnormalCount > 0 {
              Text("当前有 \(abnormalCount) 项处于冷却或停用状态")
                .font(.caption)
                .foregroundStyle(.orange)
            }
            if let lastSw = ov.recent_switches?.first, !lastSw.reason_message.isEmpty {
              Text("最近切换：\(lastSw.reason_message)")
                .font(.caption2)
                .foregroundStyle(.secondary)
                .lineLimit(2)
            }
            if let next = ov.next_model {
              Text("下次可用：\(next.provider_name) · \(next.model_id)（\(tierLabel(next.pricing_tier))）")
                .font(.caption)
                .foregroundStyle(.green)
            } else {
              Text(ov.settings.enabled ? "下次可用：暂无可用免费或已授权模型" : "AI 已关闭 · 保留原文")
                .font(.caption)
                .foregroundStyle(.secondary)
            }
          }
          .padding(.vertical, 4)
        }

        if ov.free_exhausted == true && !ov.settings.paid_enabled {
          Section {
            VStack(alignment: .leading, spacing: 8) {
              Label("免费额度已耗尽，自动调用已暂停", systemImage: "exclamationmark.circle.fill")
                .font(.subheadline.bold())
                .foregroundStyle(.orange)
              Text("只有在你明确同意后，才会在月预算内使用已配置价格的付费模型。")
                .font(.caption)
                .foregroundStyle(.secondary)
              Button("在预算内允许付费调用") {
                confirmEnablePaid = true
              }
              .buttonStyle(.borderedProminent)
              .tint(.orange)
              .font(.caption.bold())
              .accessibilityIdentifier("ai-confirm-paid-button")
            }
            .padding(.vertical, 4)
          }
          .accessibilityElement(children: .contain)
          .accessibilityIdentifier("ai-free-exhausted-banner")
        }

        Section("开关与预算") {
          Toggle("AI 功能", isOn: Binding(
            get: { ov.settings.enabled },
            set: { newVal in Task { await patchSettings(["enabled": newVal]) } }
          ))
          .accessibilityIdentifier("ai-master-toggle")

          Toggle("允许付费调用", isOn: Binding(
            get: { ov.settings.paid_enabled },
            set: { newVal in Task { await patchSettings(["paid_enabled": newVal]) } }
          ))
          .accessibilityIdentifier("ai-paid-toggle")

          HStack {
            Text("月预算（元）")
            Spacer()
            TextField("10", text: $budgetInput)
              .keyboardType(.numbersAndPunctuation)
              .multilineTextAlignment(.trailing)
              .frame(width: 90)
          }
          HStack {
            Text("日请求上限")
            Spacer()
            TextField("不限", text: $dailyReqInput)
              .keyboardType(.numbersAndPunctuation)
              .multilineTextAlignment(.trailing)
              .frame(width: 90)
          }
          HStack {
            Text("日 Token 上限")
            Spacer()
            TextField("不限", text: $dailyTokInput)
              .keyboardType(.numbersAndPunctuation)
              .multilineTextAlignment(.trailing)
              .frame(width: 90)
          }
          Button("保存预算设置") {
            var body: [String: Any] = ["monthly_budget_yuan": budgetInput]
            if let req = Int(dailyReqInput.trimmingCharacters(in: .whitespaces)), req >= 0 {
              body["daily_request_limit"] = req
            } else {
              body["clear_daily_request_limit"] = true
            }
            if let tok = Int(dailyTokInput.trimmingCharacters(in: .whitespaces)), tok >= 0 {
              body["daily_token_limit"] = tok
            } else {
              body["clear_daily_token_limit"] = true
            }
            Task { await patchSettings(body) }
          }
          .disabled(busy)
        }

        Section("模型平台") {
          ForEach(ov.providers) { provider in
            NavigationLink {
              AIProviderDetailView(reader: reader, providerID: provider.id, onChange: reload)
            } label: {
              HStack {
                VStack(alignment: .leading, spacing: 2) {
                  Text(provider.name).font(.body)
                  Text("\(kindLabel(provider.kind)) · \(provider.keys.count) Key · \(provider.models.count) 模型")
                    .font(.caption)
                    .foregroundStyle(.secondary)
                }
                Spacer()
                if !provider.enabled {
                  Text("已停用").font(.caption).foregroundStyle(.secondary)
                }
              }
            }
            .accessibilityIdentifier("ai-provider-\(provider.name)")
          }
          Button("添加平台") { showingAddProvider = true }
            .accessibilityIdentifier("ai-add-provider")
        }

        Section("调度与任务中心") {
          NavigationLink {
            AIRoutingPolicyView(reader: reader, onChange: reload)
          } label: {
            Label("功能与调度", systemImage: "slider.horizontal.3")
          }
          .accessibilityIdentifier("ai-open-policies")

          NavigationLink {
            AITaskCenterView(reader: reader, onChange: reload)
          } label: {
            HStack {
              Label("任务中心", systemImage: "tray.full")
              Spacer()
              if let js = ov.jobs_summary {
                if js.pending_reconcile > 0 {
                  Text("\(js.pending_reconcile) 待核账")
                    .font(.caption)
                    .foregroundStyle(.orange)
                } else if js.queued + js.running > 0 {
                  Text("\(js.queued + js.running) 处理中")
                    .font(.caption)
                    .foregroundStyle(.secondary)
                }
              }
            }
          }
          .accessibilityIdentifier("ai-open-tasks")

          NavigationLink {
            AIRoutingEventsView(reader: reader)
          } label: {
            Label("切换与健康记录", systemImage: "arrow.triangle.branch")
          }
          .accessibilityIdentifier("ai-open-switches")
        }

        Section("账单") {
          NavigationLink {
            AILedgerView(reader: reader)
          } label: {
            HStack {
              Label("调用账本与核账", systemImage: "list.bullet.rectangle")
              Spacer()
              if ov.month.pending_count > 0 {
                Text("\(ov.month.pending_count) 待核账")
                  .font(.caption)
                  .foregroundStyle(.orange)
              }
            }
          }
          .accessibilityIdentifier("ai-open-ledger")
        }
      } else if errorText.isEmpty {
        ProgressView().frame(maxWidth: .infinity)
      }
    }
    .navigationTitle("AI 管理")
    .task { await reload() }
    .sheet(isPresented: $showingAddProvider) {
      AddAIProviderSheet(reader: reader) {
        showingAddProvider = false
        Task { await reload() }
      }
    }
    .alert("确认开启付费调用", isPresented: $confirmEnablePaid) {
      Button("确认开启", role: .destructive) {
        Task { await patchSettings(["paid_enabled": true]) }
      }
      Button("取消", role: .cancel) {}
    } message: {
      Text("开启后，当免费额度耗尽时，仅会在本月预算（¥\(overview?.settings.monthly_budget_yuan ?? "10")）内调用已明确配置价格的付费模型。")
    }
  }
}

private struct AddAIProviderSheet: View {
  let reader: Reader
  let onDone: () -> Void
  @Environment(\.dismiss) private var dismiss
  @State private var name = ""
  @State private var kind = "volcengine"
  @State private var baseURL = "https://ark.cn-beijing.volces.com/api/v3"
  @State private var errorText = ""

  private let kinds: [(String, String, String)] = [
    ("volcengine", "火山引擎", "https://ark.cn-beijing.volces.com/api/v3"),
    ("zhipu", "智谱 GLM", "https://open.bigmodel.cn/api/paas/v4"),
    ("sensetime", "商汤日日新", "https://api.sensenova.cn/compatible-mode/v1"),
    ("openai_compat", "OpenAI 兼容", "https://api.example.com/v1"),
  ]

  var body: some View {
    NavigationStack {
      Form {
        TextField("平台名称", text: $name)
          .accessibilityIdentifier("ai-provider-name-field")
        Picker("平台类型", selection: $kind) {
          ForEach(kinds, id: \.0) { item in
            Text(item.1).tag(item.0)
          }
        }
        .onChange(of: kind) { _, newKind in
          if let hit = kinds.first(where: { $0.0 == newKind }) {
            baseURL = hit.2
          }
        }
        TextField("Base URL（HTTPS）", text: $baseURL)
          .keyboardType(.URL)
          .textInputAutocapitalization(.never)
          .autocorrectionDisabled()
          .accessibilityIdentifier("ai-provider-url-field")
        if !errorText.isEmpty {
          Text(errorText).foregroundStyle(.red).font(.footnote)
        }
      }
      .navigationTitle("添加平台")
      .toolbar {
        ToolbarItem(placement: .cancellationAction) { Button("取消") { dismiss() } }
        ToolbarItem(placement: .confirmationAction) {
          Button("保存") {
            Task {
              do {
                let body = try JSONSerialization.data(withJSONObject: [
                  "name": name, "kind": kind, "base_url": baseURL,
                ])
                _ = try await reader.data("/v1/ai/providers", method: "POST", body: body)
                onDone()
              } catch {
                errorText = Session.describeNetworkError(error)
              }
            }
          }
          .accessibilityIdentifier("ai-provider-save")
        }
      }
    }
  }
}

private struct AIProviderDetailView: View {
  private enum DetailSheet: Identifiable {
    case addKey
    case replaceKey(AIKeyItem)
    case addModel
    case addBinding(Int?)
    case editPriority(AIBindingItem)

    var id: String {
      switch self {
      case .addKey: return "addKey"
      case .replaceKey(let k): return "replaceKey-\(k.id)"
      case .addModel: return "addModel"
      case .addBinding(let id): return "addBinding-\(id ?? 0)"
      case .editPriority(let b): return "editPriority-\(b.id)"
      }
    }
  }

  let reader: Reader
  let providerID: Int
  let onChange: () async -> Void
  @State private var provider: AIProviderItem?
  @State private var errorText = ""
  @State private var activeSheet: DetailSheet?
  @State private var deleteKeyTarget: AIKeyItem?
  @State private var probingBindingIDs: Set<Int> = []
  @State private var probeFeedbacks: [Int: ProbeFeedback] = [:]

  func reload() async {
    do {
      let list: [AIProviderItem] = try await reader.load("/v1/ai/providers")
      provider = list.first(where: { $0.id == providerID })
      errorText = ""
    } catch {
      errorText = Session.describeNetworkError(error)
    }
  }

  var body: some View {
    List {
      if !errorText.isEmpty {
        Section {
          Text(errorText).foregroundStyle(.red).font(.footnote)
        }
      }
      if let p = provider {
        Section("平台信息") {
          Text(kindLabel(p.kind))
          Text(p.base_url).font(.caption).foregroundStyle(.secondary)
          Text("余额查询：未知（平台未提供查询接口）")
            .font(.caption)
            .foregroundStyle(.secondary)
          if let hs = p.health_state, hs != "healthy" {
            Text(hs == "disabled" ? "健康状态：已停用（\(p.reason_message ?? "")）" : "健康状态：冷却中（剩 \(p.cooldown_remaining_sec ?? 0)s）")
              .font(.caption)
              .foregroundStyle(hs == "disabled" ? Color.red : Color.orange)
          }
          Toggle("启用平台", isOn: Binding(
            get: { p.enabled },
            set: { val in
              Task {
                if let body = try? JSONSerialization.data(withJSONObject: ["enabled": val]) {
                  _ = try? await reader.data("/v1/ai/providers/\(p.id)", method: "PATCH", body: body)
                  await reload()
                  await onChange()
                }
              }
            }
          ))
        }

        Section("密钥（手机不保存明文）") {
          ForEach(p.keys) { key in
            let boundModels = p.bindings.filter { $0.key_id == key.id }.map(\.model_code)
            VStack(alignment: .leading, spacing: 6) {
              HStack {
                Text(key.name).font(.body.bold())
                Spacer()
                Text(key.secret_status == "ready" ? "已加密" : (key.secret_status == "unreadable" ? "需重录" : "缺失"))
                  .font(.caption)
                  .foregroundStyle(key.secret_status == "ready" ? Color.green : Color.orange)
              }
              Text("指纹 \(key.secret_fingerprint) · 版本 v\(key.key_version)\(key.quota_group.isEmpty ? "" : " · 共享组 \(key.quota_group)")")
                .font(.caption2)
                .foregroundStyle(.secondary)
              if let hs = key.health_state, hs != "healthy" {
                Text(hs == "disabled" ? "密钥已停用：\(key.reason_message ?? "")" : "冷却中（剩 \(key.cooldown_remaining_sec ?? 0)s）")
                  .font(.caption2)
                  .foregroundStyle(hs == "disabled" ? Color.red : Color.orange)
              }
              if (key.today_requests ?? 0) > 0 {
                Text("今日调用 \(key.today_requests ?? 0) 次 · \(key.today_tokens ?? 0) Tokens")
                  .font(.caption2)
                  .foregroundStyle(.secondary)
              }
              Text(boundModels.isEmpty ? "暂未关联模型" : "已关联：\(boundModels.joined(separator: "、"))")
                .font(.caption2)
                .foregroundStyle(.secondary)
              HStack(spacing: 12) {
                Button("替换密钥") { activeSheet = .replaceKey(key) }
                  .buttonStyle(.borderless)
                  .font(.caption.weight(.medium))
                  .accessibilityIdentifier("ai-key-replace-\(key.name)")
                if !p.models.isEmpty {
                  Button("关联模型") {
                    activeSheet = .addBinding(key.id)
                  }
                  .buttonStyle(.borderless)
                  .font(.caption.weight(.medium))
                  .accessibilityIdentifier("ai-key-bind-\(key.name)")
                }
                Spacer()
                Button("删除", role: .destructive) {
                  deleteKeyTarget = key
                }
                .buttonStyle(.borderless)
                .font(.caption.weight(.medium))
                .accessibilityIdentifier("ai-key-delete-\(key.name)")
              }
              .padding(.top, 2)
            }
            .padding(.vertical, 4)
          }
          Button("添加密钥") { activeSheet = .addKey }
            .accessibilityIdentifier("ai-add-key")
        }

        Section("模型与接入点") {
          ForEach(p.models) { model in
            VStack(alignment: .leading, spacing: 4) {
              HStack {
                Text(model.model_id).font(.body)
                Spacer()
                if model.is_endpoint {
                  Text("ep 接入点").font(.caption2).foregroundStyle(.secondary)
                }
              }
              HStack {
                Text(tierLabel(model.pricing_tier)).font(.caption).foregroundStyle(.secondary)
                Spacer()
                Button("删除", role: .destructive) {
                  Task {
                    _ = try? await reader.data("/v1/ai/models/\(model.id)", method: "DELETE")
                    await reload()
                    await onChange()
                  }
                }
                .buttonStyle(.borderless)
                .font(.caption.weight(.medium))
                .accessibilityIdentifier("ai-model-delete-\(model.model_id)")
              }
            }
            .padding(.vertical, 2)
          }
          Button("添加模型 ID / ep") { activeSheet = .addModel }
            .accessibilityIdentifier("ai-add-model")
        }

        Section("密钥与模型关联") {
          ForEach(p.bindings) { binding in
            VStack(alignment: .leading, spacing: 6) {
              HStack {
                Text("\(binding.key_name) → \(binding.model_code)").font(.subheadline)
                if !binding.enabled {
                  Text("已停用")
                    .font(.caption2.bold())
                    .padding(.horizontal, 6)
                    .padding(.vertical, 2)
                    .background(Color.orange.opacity(0.16), in: Capsule())
                    .foregroundStyle(.orange)
                }
                Spacer()
                Text("优先级 \(binding.priority)").font(.caption).foregroundStyle(.secondary)
              }
              if let hs = binding.health_state, hs != "healthy" {
                Text(hs == "disabled" ? "已停用：\(binding.reason_message ?? "")" : "冷却中（剩 \(binding.cooldown_remaining_sec ?? 0)s）")
                  .font(.caption2)
                  .foregroundStyle(hs == "disabled" ? Color.red : Color.orange)
              }
              if (binding.today_requests ?? 0) > 0 {
                Text("今日调用 \(binding.today_requests ?? 0) 次 · \(binding.today_tokens ?? 0) Tokens")
                  .font(.caption2)
                  .foregroundStyle(.secondary)
              }
              HStack(spacing: 12) {
                Button(binding.enabled ? "停用" : "启用") {
                  Task {
                    if let body = try? JSONSerialization.data(withJSONObject: ["enabled": !binding.enabled]) {
                      _ = try? await reader.data("/v1/ai/bindings/\(binding.id)", method: "PATCH", body: body)
                      await reload()
                      await onChange()
                    }
                  }
                }
                .buttonStyle(.borderless)
                .font(.caption.weight(.medium))
                .accessibilityIdentifier("ai-binding-toggle-\(binding.model_code)")

                Button("改优先级") {
                  activeSheet = .editPriority(binding)
                }
                .buttonStyle(.borderless)
                .font(.caption.weight(.medium))
                .accessibilityIdentifier("ai-binding-priority-\(binding.model_code)")

                if binding.pricing_tier == "free_verified" {
                  let isProbing = probingBindingIDs.contains(binding.id)
                  Button(isProbing ? "探测中…" : "免费探测") {
                    probingBindingIDs.insert(binding.id)
                    Task {
                      defer { probingBindingIDs.remove(binding.id) }
                      do {
                        let data = try await reader.data("/v1/ai/bindings/\(binding.id)/probe", method: "POST")
                        let parsed = try? JSONDecoder().decode(ProbeResponse.self, from: data)
                        let rawReply = (parsed?.reply ?? "")
                          .replacingOccurrences(of: "\n", with: " ")
                          .trimmingCharacters(in: .whitespacesAndNewlines)
                        let reply = rawReply.count > 40 ? String(rawReply.prefix(40)) + "…" : rawReply
                        probeFeedbacks[binding.id] = ProbeFeedback(
                          ok: true,
                          message: reply.isEmpty ? "探测成功" : "探测成功：\(reply)"
                        )
                      } catch {
                        probeFeedbacks[binding.id] = ProbeFeedback(
                          ok: false,
                          message: "探测失败：\(Session.describeNetworkError(error))"
                        )
                      }
                    }
                  }
                  .buttonStyle(.borderless)
                  .disabled(isProbing)
                  .font(.caption.weight(.medium))
                  .accessibilityIdentifier("ai-binding-probe-\(binding.model_code)")
                }

                Spacer()

                Button("移除", role: .destructive) {
                  Task {
                    _ = try? await reader.data("/v1/ai/bindings/\(binding.id)", method: "DELETE")
                    await reload()
                    await onChange()
                  }
                }
                .buttonStyle(.borderless)
                .font(.caption.weight(.medium))
                .accessibilityIdentifier("ai-binding-remove-\(binding.model_code)")
              }
              .padding(.top, 2)

              if probingBindingIDs.contains(binding.id) {
                HStack(spacing: 6) {
                  ProgressView().controlSize(.mini)
                  Text("正在探测连接…")
                    .font(.caption2)
                    .foregroundStyle(.secondary)
                }
                .accessibilityIdentifier("ai-binding-probe-loading-\(binding.model_code)")
              } else if let fb = probeFeedbacks[binding.id] {
                Label(fb.message, systemImage: fb.ok ? "checkmark.circle.fill" : "exclamationmark.triangle.fill")
                  .font(.caption2)
                  .foregroundStyle(fb.ok ? Color.green : Color.red)
                  .fixedSize(horizontal: false, vertical: true)
                  .accessibilityIdentifier("ai-binding-probe-result-\(binding.model_code)")
              }
            }
            .padding(.vertical, 2)
          }
          if !p.keys.isEmpty && !p.models.isEmpty {
            Button("新增关联（单密钥多选模型）") {
              activeSheet = .addBinding(nil)
            }
            .accessibilityIdentifier("ai-add-binding")
          } else if p.bindings.isEmpty {
            Text("请先添加密钥和模型后再关联")
              .font(.caption)
              .foregroundStyle(.secondary)
          }
        }
      }
    }
    .navigationTitle(provider?.name ?? "平台详情")
    .task { await reload() }
    .alert("删除密钥", isPresented: Binding(
      get: { deleteKeyTarget != nil },
      set: { if !$0 { deleteKeyTarget = nil } }
    )) {
      Button("确认删除", role: .destructive) {
        guard let target = deleteKeyTarget else { return }
        deleteKeyTarget = nil
        Task {
          _ = try? await reader.data("/v1/ai/keys/\(target.id)", method: "DELETE")
          await reload()
          await onChange()
        }
      }
      Button("取消", role: .cancel) { deleteKeyTarget = nil }
    } message: {
      Text("删除「\(deleteKeyTarget?.name ?? "")」将解除它与模型的关联，其他密钥的关联不受影响。")
    }
    .sheet(item: $activeSheet) { sheet in
      switch sheet {
      case .addKey:
        KeyFormSheet(reader: reader, providerID: providerID, existingKey: nil) {
          activeSheet = nil
          Task { await reload(); await onChange() }
        }
      case .replaceKey(let target):
        KeyFormSheet(reader: reader, providerID: providerID, existingKey: target) {
          activeSheet = nil
          Task { await reload(); await onChange() }
        }
      case .addModel:
        ModelFormSheet(reader: reader, providerID: providerID) {
          activeSheet = nil
          Task { await reload(); await onChange() }
        }
      case .addBinding(let initialKeyID):
        if let p = provider {
          BindingFormSheet(
            reader: reader,
            keys: p.keys,
            models: p.models,
            existingBindings: p.bindings,
            initialKeyID: initialKeyID
          ) {
            activeSheet = nil
            Task { await reload(); await onChange() }
          }
        }
      case .editPriority(let target):
        PriorityEditSheet(reader: reader, binding: target) {
          activeSheet = nil
          Task { await reload(); await onChange() }
        }
      }
    }
  }
}

private struct PriorityEditSheet: View {
  let reader: Reader
  let binding: AIBindingItem
  let onDone: () -> Void
  @Environment(\.dismiss) private var dismiss
  @State private var priorityInput: String
  @State private var errorText = ""
  @State private var saving = false

  init(reader: Reader, binding: AIBindingItem, onDone: @escaping () -> Void) {
    self.reader = reader
    self.binding = binding
    self.onDone = onDone
    _priorityInput = State(initialValue: String(binding.priority))
  }

  private var currentVal: Int {
    min(10000, max(0, Int(priorityInput.trimmingCharacters(in: .whitespaces)) ?? binding.priority))
  }

  var body: some View {
    NavigationStack {
      Form {
        Section {
          Text("\(binding.key_name) → \(binding.model_code)")
            .font(.subheadline)
            .foregroundStyle(.secondary)
          TextField("数字越小越优先", text: $priorityInput)
            .keyboardType(.numbersAndPunctuation)
            .accessibilityIdentifier("ai-priority-field")
          Stepper(
            "优先级：\(currentVal)",
            value: Binding(
              get: { currentVal },
              set: { priorityInput = String($0) }
            ),
            in: 0...10000
          )
        } footer: {
          Text("数字越小越优先调用（0–10000）。")
        }
        if !errorText.isEmpty {
          Section {
            Text(errorText).foregroundStyle(.red).font(.footnote)
          }
        }
      }
      .navigationTitle("修改优先级")
      .toolbar {
        ToolbarItem(placement: .cancellationAction) { Button("取消") { dismiss() } }
        ToolbarItem(placement: .confirmationAction) {
          Button(saving ? "保存中…" : "保存") {
            let val = currentVal
            saving = true
            Task {
              defer { saving = false }
              do {
                let body = try JSONSerialization.data(withJSONObject: ["priority": val])
                _ = try await reader.data("/v1/ai/bindings/\(binding.id)", method: "PATCH", body: body)
                onDone()
              } catch {
                errorText = Session.describeNetworkError(error)
              }
            }
          }
          .disabled(saving)
          .accessibilityIdentifier("ai-priority-save")
        }
      }
    }
  }
}

private struct KeyFormSheet: View {
  let reader: Reader
  let providerID: Int
  let existingKey: AIKeyItem?
  let onDone: () -> Void
  @Environment(\.dismiss) private var dismiss
  @State private var name = ""
  @State private var secret = ""
  @State private var quotaGroup = ""
  @State private var errorText = ""

  var body: some View {
    NavigationStack {
      Form {
        if existingKey == nil {
          TextField("密钥名称（如 Key 1）", text: $name)
            .accessibilityIdentifier("ai-key-name-field")
        }
        SecureField("输入 API Key（提交即清空）", text: $secret)
          .textInputAutocapitalization(.never)
          .autocorrectionDisabled()
          .accessibilityIdentifier("ai-key-secret-field")
        TextField("共享额度组（可选，同组共跳过）", text: $quotaGroup)
          .textInputAutocapitalization(.never)
          .autocorrectionDisabled()
          .accessibilityIdentifier("ai-key-quota-group-field")
        Text("密钥仅提交至 NAS 加密保存，手机不持久化。")
          .font(.caption)
          .foregroundStyle(.secondary)
        if !errorText.isEmpty {
          Text(errorText).foregroundStyle(.red).font(.footnote)
        }
      }
      .navigationTitle(existingKey == nil ? "添加密钥" : "替换密钥")
      .onAppear {
        if let existing = existingKey, quotaGroup.isEmpty {
          quotaGroup = existing.quota_group
        }
      }
      .onDisappear { secret = "" }
      .toolbar {
        ToolbarItem(placement: .cancellationAction) { Button("取消") { secret = ""; dismiss() } }
        ToolbarItem(placement: .confirmationAction) {
          Button("保存") {
            let submittedSecret = secret
            let submittedGroup = quotaGroup.trimmingCharacters(in: .whitespaces)
            secret = ""
            Task {
              do {
                if let existing = existingKey {
                  let body = try JSONSerialization.data(withJSONObject: [
                    "api_key": submittedSecret, "quota_group": submittedGroup,
                  ])
                  _ = try await reader.data("/v1/ai/keys/\(existing.id)", method: "PATCH", body: body)
                } else {
                  let body = try JSONSerialization.data(withJSONObject: [
                    "name": name, "api_key": submittedSecret, "quota_group": submittedGroup,
                  ])
                  _ = try await reader.data("/v1/ai/providers/\(providerID)/keys", method: "POST", body: body)
                }
                onDone()
              } catch {
                errorText = Session.describeNetworkError(error)
              }
            }
          }
          .accessibilityIdentifier("ai-key-save")
        }
      }
    }
  }
}

private struct ModelFormSheet: View {
  let reader: Reader
  let providerID: Int
  let onDone: () -> Void
  @Environment(\.dismiss) private var dismiss
  @State private var modelID = ""
  @State private var isEndpoint = false
  @State private var pricingTier = "free_verified"
  @State private var errorText = ""

  var body: some View {
    NavigationStack {
      Form {
        TextField("Model ID 或 ep 接入点", text: $modelID)
          .textInputAutocapitalization(.never)
          .autocorrectionDisabled()
          .accessibilityIdentifier("ai-model-id-field")
        Toggle("这是 Endpoint ID (ep)", isOn: $isEndpoint)
        Picker("计费类型", selection: $pricingTier) {
          Text("已核实免费").tag("free_verified")
          Text("付费").tag("paid")
          Text("赠金（非免费）").tag("grant")
          Text("价格未知").tag("unknown")
        }
        if !errorText.isEmpty {
          Text(errorText).foregroundStyle(.red).font(.footnote)
        }
      }
      .navigationTitle("添加模型")
      .toolbar {
        ToolbarItem(placement: .cancellationAction) { Button("取消") { dismiss() } }
        ToolbarItem(placement: .confirmationAction) {
          Button("保存") {
            Task {
              do {
                let body = try JSONSerialization.data(withJSONObject: [
                  "model_id": modelID,
                  "is_endpoint": isEndpoint,
                  "pricing_tier": pricingTier,
                ])
                _ = try await reader.data("/v1/ai/providers/\(providerID)/models", method: "POST", body: body)
                onDone()
              } catch {
                errorText = Session.describeNetworkError(error)
              }
            }
          }
          .accessibilityIdentifier("ai-model-save")
        }
      }
    }
  }
}

private struct BindingFormSheet: View {
  let reader: Reader
  let keys: [AIKeyItem]
  let models: [AIModelItem]
  let existingBindings: [AIBindingItem]
  let initialKeyID: Int?
  let onDone: () -> Void
  @Environment(\.dismiss) private var dismiss
  @State private var keyID = 0
  @State private var selectedModelIDs: Set<Int> = []
  @State private var priority = "100"
  @State private var errorText = ""
  @State private var saving = false

  private var alreadyBoundModelIDs: Set<Int> {
    Set(existingBindings.filter { $0.key_id == keyID }.map(\.model_row_id))
  }

  private func preselectFirstUnbound() {
    let bound = alreadyBoundModelIDs
    selectedModelIDs = selectedModelIDs.subtracting(bound)
    if selectedModelIDs.isEmpty, let first = models.first(where: { !bound.contains($0.id) }) {
      selectedModelIDs.insert(first.id)
    }
  }

  var body: some View {
    NavigationStack {
      Form {
        Picker("选择密钥", selection: $keyID) {
          ForEach(keys) { k in Text(k.name).tag(k.id) }
        }
        .onChange(of: keyID) { _, _ in preselectFirstUnbound() }

        Section("选择要关联的模型（可多选）") {
          ForEach(models) { m in
            let isBound = alreadyBoundModelIDs.contains(m.id)
            let isSelected = selectedModelIDs.contains(m.id)
            Button {
              guard !isBound else { return }
              if isSelected {
                selectedModelIDs.remove(m.id)
              } else {
                selectedModelIDs.insert(m.id)
              }
            } label: {
              HStack {
                Image(systemName: isBound ? "checkmark.circle" : (isSelected ? "checkmark.circle.fill" : "circle"))
                  .foregroundStyle(isBound ? Color.secondary : (isSelected ? Color.accentColor : Color.secondary))
                VStack(alignment: .leading, spacing: 2) {
                  Text(m.model_id).foregroundStyle(isBound ? Color.secondary : Color.primary)
                  Text(tierLabel(m.pricing_tier)).font(.caption2).foregroundStyle(.secondary)
                }
                Spacer()
                if isBound {
                  Text("已关联").font(.caption).foregroundStyle(.secondary)
                }
              }
            }
            .buttonStyle(.borderless)
            .disabled(isBound)
            .accessibilityIdentifier("ai-bind-model-\(m.model_id)")
          }
        }

        TextField("优先级（数字越小越优先）", text: $priority)
          .keyboardType(.numbersAndPunctuation)
        if !errorText.isEmpty {
          Text(errorText).foregroundStyle(.red).font(.footnote)
        }
      }
      .navigationTitle("新增关联")
      .onAppear {
        if keyID == 0 { keyID = initialKeyID ?? keys.first?.id ?? 0 }
        preselectFirstUnbound()
      }
      .toolbar {
        ToolbarItem(placement: .cancellationAction) { Button("取消") { dismiss() } }
        ToolbarItem(placement: .confirmationAction) {
          Button(saving ? "保存中…" : "保存") {
            let targets = selectedModelIDs.subtracting(alreadyBoundModelIDs).sorted()
            guard !targets.isEmpty else {
              errorText = "请至少选择一个未关联的模型"
              return
            }
            saving = true
            let prio = max(0, Int(priority.trimmingCharacters(in: .whitespaces)) ?? 100)
            Task {
              defer { saving = false }
              do {
                for modelRowID in targets {
                  let body = try JSONSerialization.data(withJSONObject: [
                    "key_id": keyID,
                    "model_row_id": modelRowID,
                    "priority": prio,
                  ])
                  _ = try await reader.data("/v1/ai/bindings", method: "POST", body: body)
                }
                onDone()
              } catch {
                errorText = Session.describeNetworkError(error)
              }
            }
          }
          .disabled(saving)
          .accessibilityIdentifier("ai-binding-save")
        }
      }
    }
  }
}

private struct AILedgerView: View {
  let reader: Reader
  @State private var items: [AILedgerItem] = []
  @State private var errorText = ""
  @State private var reconcileTarget: AILedgerItem?
  @State private var actualYuan = "0"

  func reload() async {
    do {
      let res: AILedgerResponse = try await reader.load("/v1/ai/ledger")
      items = res.items
      errorText = ""
    } catch {
      errorText = Session.describeNetworkError(error)
    }
  }

  var body: some View {
    List {
      if !errorText.isEmpty {
        Text(errorText).foregroundStyle(.red).font(.footnote)
      }
      if items.isEmpty {
        Text("本月暂无调用记录").foregroundStyle(.secondary)
      }
      ForEach(items) { row in
        VStack(alignment: .leading, spacing: 4) {
          HStack {
            Text(row.model_id).font(.subheadline.bold())
            Spacer()
            Text(row.status)
              .font(.caption)
              .foregroundStyle(row.status == "pending_reconcile" ? Color.orange : Color.secondary)
          }
          Text("预留 \(formatMicroYuan(row.reserved_micro_yuan)) · 实付 \(formatMicroYuan(row.actual_micro_yuan)) · Tokens \(row.input_tokens + row.output_tokens + row.reasoning_tokens)")
            .font(.caption)
            .foregroundStyle(.secondary)
          if row.status == "pending_reconcile" {
            Button("人工核账") {
              actualYuan = String(format: "%.4f", Double(row.reserved_micro_yuan) / 1_000_000.0)
              reconcileTarget = row
            }
            .buttonStyle(.borderless)
            .font(.caption.bold())
          }
        }
        .padding(.vertical, 2)
      }
    }
    .navigationTitle("调用账本")
    .task { await reload() }
    .alert("人工核账", isPresented: Binding(
      get: { reconcileTarget != nil },
      set: { if !$0 { reconcileTarget = nil } }
    )) {
      TextField("实际金额（元）", text: $actualYuan).keyboardType(.numbersAndPunctuation)
      Button("确认金额") {
        guard let target = reconcileTarget else { return }
        Task {
          if let body = try? JSONSerialization.data(withJSONObject: ["actual_yuan": actualYuan, "note": "手机端人工核账"]) {
            _ = try? await reader.data("/v1/ai/ledger/\(target.id)/reconcile", method: "POST", body: body)
            await reload()
          }
        }
      }
      Button("释放预留（未计费）") {
        guard let target = reconcileTarget else { return }
        Task {
          if let body = try? JSONSerialization.data(withJSONObject: ["release": true, "note": "确认未计费释放"]) {
            _ = try? await reader.data("/v1/ai/ledger/\(target.id)/reconcile", method: "POST", body: body)
            await reload()
          }
        }
      }
      Button("取消", role: .cancel) {}
    }
  }
}
