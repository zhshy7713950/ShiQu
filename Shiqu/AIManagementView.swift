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
  return String(format: "¥%.2f", yuan)
}

private func formatMicroYuanExact(_ micro: Int?) -> String {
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

private struct AIFeedbackListView: View {
  let reader: Reader
  @State private var items: [AIFeedbackItem] = []
  @State private var message = ""
  @State private var errorText = ""
  @Environment(\.colorScheme) private var scheme

  func reload() async {
    do {
      items = try await reader.load("/v1/ai/feedback")
      errorText = ""
    } catch {
      errorText = Session.describeNetworkError(error)
    }
  }

  private func deleteItem(_ id: Int) async {
    _ = try? await reader.data("/v1/ai/feedback/\(id)", method: "DELETE")
    await reload()
  }

  private func clearAll() async {
    _ = try? await reader.data("/v1/ai/feedback", method: "DELETE")
    message = "已清空本地反馈记录"
    await reload()
  }

  var body: some View {
    ScrollView {
      VStack(alignment: .leading, spacing: 12) {
        if !errorText.isEmpty {
          Text(errorText)
            .font(.footnote)
            .foregroundStyle(Theme.statusDanger)
            .padding(12)
            .frame(maxWidth: .infinity, alignment: .leading)
            .background(Theme.statusDanger.opacity(0.1), in: RoundedRectangle(cornerRadius: 12))
        }
        if !message.isEmpty {
          Text(message)
            .font(.footnote)
            .foregroundStyle(Theme.noteForeground(scheme))
            .padding(12)
            .frame(maxWidth: .infinity, alignment: .leading)
            .background(Theme.noteBackground(scheme), in: RoundedRectangle(cornerRadius: 12))
        }
        Text("所有反馈仅存储在 NAS 本地，绝不发送给任何第三方模型平台。")
          .font(.caption)
          .foregroundStyle(Theme.noteForeground(scheme))
          .padding(12)
          .frame(maxWidth: .infinity, alignment: .leading)
          .background(Theme.noteBackground(scheme), in: RoundedRectangle(cornerRadius: 12))

        if items.isEmpty {
          ShiquCard {
            Text("暂无反馈记录")
              .font(.subheadline)
              .foregroundStyle(.secondary)
              .frame(maxWidth: .infinity, alignment: .center)
              .padding(.vertical, 24)
          }
        } else {
          ShiquSectionHeader("本地记录（\(items.count)）")
          ShiquCard(padding: 0) {
            ForEach(Array(items.enumerated()), id: \.element.id) { idx, item in
              VStack(alignment: .leading, spacing: 6) {
                HStack {
                  Text(item.post_title?.isEmpty == false ? item.post_title! : "文章 #\(item.post_id)")
                    .font(.subheadline.bold())
                    .lineLimit(1)
                  Spacer()
                  Button("删除", role: .destructive) {
                    Task { await deleteItem(item.id) }
                  }
                  .font(.caption.weight(.medium))
                  .padding(.horizontal, 10)
                  .padding(.vertical, 4)
                  .background(Theme.statusDanger.opacity(0.1), in: Capsule())
                  .foregroundStyle(Theme.statusDanger)
                }
                Text("\(item.target_type) · \(item.issue_type)")
                  .font(.caption)
                  .foregroundStyle(.secondary)
                if !item.note.isEmpty {
                  Text(item.note).font(.footnote)
                }
                Text("模型：\(item.result_model_id ?? "—") · 版本：\(item.result_content_hash ?? "—")")
                  .font(.caption2)
                  .foregroundStyle(.secondary)
              }
              .padding(.horizontal, 16)
              .padding(.vertical, 12)
              if idx < items.count - 1 {
                Divider().padding(.leading, 16)
              }
            }
          }

          Button {
            Task { await clearAll() }
          } label: {
            Text("清空全部反馈")
              .font(.subheadline.bold())
              .foregroundStyle(Theme.statusDanger)
              .frame(maxWidth: .infinity)
              .padding(.vertical, 14)
              .background(Theme.cardSurface, in: RoundedRectangle(cornerRadius: 16))
          }
          .accessibilityIdentifier("ai-feedback-clear-all")
        }
      }
      .padding(14)
    }
    .background(Theme.pageBackground)
    .navigationTitle("反馈记录")
    .navigationBarTitleDisplayMode(.inline)
    .task { await reload() }
  }
}

private struct AIBudgetUsageView: View {
  let reader: Reader
  let overview: AIOverview?
  let onSaved: () async -> Void
  @State private var budgetInput = "10"
  @State private var dailyReqInput = ""
  @State private var dailyTokInput = ""
  @State private var busy = false
  @State private var message = ""
  @State private var errorText = ""
  @Environment(\.colorScheme) private var scheme

  private func saveBudget() async {
    busy = true
    message = ""
    errorText = ""
    defer { busy = false }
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
    do {
      let data = try JSONSerialization.data(withJSONObject: body)
      _ = try await reader.data("/v1/ai/settings", method: "PUT", body: data)
      message = "预算设置已保存"
      await onSaved()
    } catch {
      errorText = Session.describeNetworkError(error)
    }
  }

  var body: some View {
    ScrollView {
      VStack(alignment: .leading, spacing: 14) {
        if let ov = overview {
          let budgetNum = Double(ov.settings.monthly_budget_yuan ?? "10") ?? 10.0
          VStack(alignment: .leading, spacing: 6) {
            Text("本月费用 · \(ov.month.month_key)")
              .font(.caption)
              .foregroundStyle(Theme.aiTraySecondary(scheme))
            Text("\(formatMicroYuan(ov.month.committed_micro_yuan)) / ¥\(ov.settings.monthly_budget_yuan ?? "10")")
              .font(.title.bold())
              .monospacedDigit()
              .foregroundStyle(Theme.aiTrayPrimary(scheme))
            Text("实付 \(formatMicroYuanExact(ov.month.settled_micro_yuan)) · 预留 \(formatMicroYuanExact(ov.month.reserved_micro_yuan)) · 待核账 \(formatMicroYuanExact(ov.month.pending_micro_yuan))")
              .font(.caption2)
              .foregroundStyle(Theme.aiTraySecondary(scheme))
            Divider().background(Theme.aiTraySecondary(scheme).opacity(0.25)).padding(.vertical, 2)
            Text("提醒阈值（\(ov.settings.alert_threshold_pct)%）：¥\(String(format: "%.2f", budgetNum * Double(ov.settings.alert_threshold_pct) / 100.0))")
              .font(.caption)
              .foregroundStyle(Theme.aiTraySecondary(scheme))
            Text("今日：\(ov.day.requests) / \(ov.settings.daily_request_limit.map(String.init) ?? "不限") 次 · \(ov.day.tokens) / \(ov.settings.daily_token_limit.map(String.init) ?? "不限") Tokens")
              .font(.caption)
              .foregroundStyle(Theme.aiTraySecondary(scheme))
          }
          .padding(18)
          .frame(maxWidth: .infinity, alignment: .leading)
          .background(Theme.aiTrayBackground(scheme), in: RoundedRectangle(cornerRadius: 18, style: .continuous))
        }

        if !message.isEmpty {
          Text(message)
            .font(.footnote)
            .foregroundStyle(Theme.noteForeground(scheme))
            .padding(12)
            .frame(maxWidth: .infinity, alignment: .leading)
            .background(Theme.noteBackground(scheme), in: RoundedRectangle(cornerRadius: 12))
        }
        if !errorText.isEmpty {
          Text(errorText)
            .font(.footnote)
            .foregroundStyle(Theme.statusDanger)
            .padding(12)
            .frame(maxWidth: .infinity, alignment: .leading)
            .background(Theme.statusDanger.opacity(0.1), in: RoundedRectangle(cornerRadius: 12))
        }

        ShiquSectionHeader("预算上限")
        ShiquCard {
          VStack(alignment: .leading, spacing: 12) {
            labeledInput("每月预算（元）", placeholder: "10", text: $budgetInput)
            labeledInput("日请求上限（留空不限）", placeholder: "不限", text: $dailyReqInput)
            labeledInput("日 Token 上限（留空不限）", placeholder: "不限", text: $dailyTokInput)
          }
        }

        Button {
          Task { await saveBudget() }
        } label: {
          Text(busy ? "保存中…" : "保存预算设置")
            .font(.subheadline.bold())
            .foregroundStyle(Theme.inkPrimaryText(scheme))
            .frame(maxWidth: .infinity)
            .padding(.vertical, 14)
            .background(Theme.inkPrimary(scheme), in: RoundedRectangle(cornerRadius: 14, style: .continuous))
        }
        .disabled(busy)
        .accessibilityIdentifier("ai-budget-save")

        Text("免费额度耗尽后暂停调用，付费需另行开启确认。NAS 估算费用不等于平台实际账单。")
          .font(.caption)
          .foregroundStyle(.secondary)
          .padding(.horizontal, 4)
      }
      .padding(14)
    }
    .background(Theme.pageBackground)
    .navigationTitle("预算与用量")
    .navigationBarTitleDisplayMode(.inline)
    .onAppear {
      if let ov = overview {
        budgetInput = ov.settings.monthly_budget_yuan ?? "10"
        dailyReqInput = ov.settings.daily_request_limit.map(String.init) ?? ""
        dailyTokInput = ov.settings.daily_token_limit.map(String.init) ?? ""
      }
    }
  }

  private func labeledInput(_ label: String, placeholder: String, text: Binding<String>) -> some View {
    VStack(alignment: .leading, spacing: 6) {
      Text(label)
        .font(.caption.weight(.medium))
        .foregroundStyle(.secondary)
      TextField(placeholder, text: text)
        .keyboardType(.numbersAndPunctuation)
        .padding(.horizontal, 12)
        .padding(.vertical, 10)
        .background(Color(uiColor: .systemBackground), in: RoundedRectangle(cornerRadius: 10))
        .overlay(
          RoundedRectangle(cornerRadius: 10)
            .stroke(Color.primary.opacity(0.12), lineWidth: 1)
        )
    }
  }
}

struct AIManagementView: View {
  let reader: Reader
  @State private var overview: AIOverview?
  @State private var errorText = ""
  @State private var showingAddProvider = false
  @State private var busy = false
  @State private var confirmEnablePaid = false
  @Environment(\.colorScheme) private var scheme

  func reload() async {
    do {
      let ov: AIOverview = try await reader.load("/v1/ai/overview")
      overview = ov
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

  private func providerDotColor(_ p: AIProviderItem) -> Color {
    if !p.enabled { return Theme.statusWarning }
    if p.health_state == "disabled" { return Theme.statusDanger }
    if p.health_state == "cooldown" { return Theme.statusWarning }
    let hasReadyKey = p.keys.contains { $0.enabled && $0.secret_status == "ready" }
    let hasEnabledBinding = p.bindings.contains { $0.enabled && $0.health_state != "disabled" }
    return (hasReadyKey && hasEnabledBinding) ? Theme.statusHealthy : Theme.statusWarning
  }

  private func providerRightText(_ p: AIProviderItem) -> String {
    if p.keys.isEmpty && p.models.isEmpty { return "配置" }
    return "\(p.keys.count) Key · \(p.models.count) 模型"
  }

  private func menuRow(_ title: String, icon: String, trailing: String = "", trailingColor: Color = .secondary) -> some View {
    HStack(spacing: 12) {
      Image(systemName: icon)
        .font(.subheadline)
        .foregroundStyle(Theme.accentText(scheme))
        .frame(width: 22)
      Text(title)
        .font(.body)
        .foregroundStyle(.primary)
      Spacer()
      if !trailing.isEmpty {
        Text(trailing)
          .font(.caption)
          .foregroundStyle(trailingColor)
      }
      Image(systemName: "chevron.right")
        .font(.caption.weight(.semibold))
        .foregroundStyle(Color(uiColor: .tertiaryLabel))
    }
    .padding(.horizontal, 16)
    .padding(.vertical, 14)
    .contentShape(Rectangle())
  }

  var body: some View {
    ScrollView {
      VStack(alignment: .leading, spacing: 14) {
        if !errorText.isEmpty {
          Text(errorText)
            .font(.footnote)
            .foregroundStyle(Theme.statusDanger)
            .padding(12)
            .frame(maxWidth: .infinity, alignment: .leading)
            .background(Theme.statusDanger.opacity(0.1), in: RoundedRectangle(cornerRadius: 12))
        }

        if let ov = overview {
          // Hero yellow summary tray matching prototype/tour-v4.png
          VStack(alignment: .leading, spacing: 6) {
            Text("本月费用 · \(ov.settings.paid_enabled ? "自动付费已开" : "自动付费关闭")")
              .font(.caption)
              .foregroundStyle(Theme.aiTraySecondary(scheme))
            Text("\(formatMicroYuan(ov.month.committed_micro_yuan)) / ¥\(ov.settings.monthly_budget_yuan ?? "10")")
              .font(.system(size: 28, weight: .bold))
              .monospacedDigit()
              .foregroundStyle(Theme.aiTrayPrimary(scheme))
            Text("实付 \(formatMicroYuanExact(ov.month.settled_micro_yuan)) · 预留 \(formatMicroYuanExact(ov.month.reserved_micro_yuan)) · 今日 \(ov.day.requests) 次")
              .font(.caption2)
              .foregroundStyle(Theme.aiTraySecondary(scheme))
            Spacer().frame(height: 6)
            Text("下一次自动调用")
              .font(.caption)
              .foregroundStyle(Theme.aiTraySecondary(scheme))
            if let next = ov.next_model {
              Text("\(next.provider_name) · \(next.model_id)")
                .font(.subheadline.bold())
                .foregroundStyle(Theme.aiTrayPrimary(scheme))
            } else {
              Text(ov.settings.enabled ? "暂无可用免费或已授权模型" : "已暂停 · 保留原文")
                .font(.subheadline.bold())
                .foregroundStyle(Theme.aiTrayPrimary(scheme))
            }
            if let lastSw = ov.recent_switches?.first, !lastSw.reason_message.isEmpty {
              Text("最近切换：\(lastSw.reason_message)")
                .font(.caption2)
                .foregroundStyle(Theme.aiTraySecondary(scheme))
                .lineLimit(1)
            }
          }
          .padding(18)
          .frame(maxWidth: .infinity, alignment: .leading)
          .background(Theme.aiTrayBackground(scheme), in: RoundedRectangle(cornerRadius: 18, style: .continuous))

          if !ov.secret_material.available && ov.secret_material.unreadable_keys > 0 {
            Label("缺少解密材料，已禁用模型调用；文章与旧结果仍可读，请重新录入密钥。", systemImage: "key.slash")
              .font(.footnote)
              .foregroundStyle(Theme.statusWarning)
              .padding(12)
              .frame(maxWidth: .infinity, alignment: .leading)
              .background(Theme.statusWarning.opacity(0.14), in: RoundedRectangle(cornerRadius: 14))
          }

          ForEach(ov.alerts.filter { $0.acknowledged_at == nil }) { alert in
            HStack(alignment: .top, spacing: 8) {
              Image(systemName: "exclamationmark.triangle.fill")
                .foregroundStyle(Theme.statusWarning)
              Text(alert.message)
                .font(.footnote)
                .foregroundStyle(.primary)
              Spacer()
              Button("知道了") {
                Task {
                  _ = try? await reader.data("/v1/ai/alerts/\(alert.id)/ack", method: "POST")
                  await reload()
                }
              }
              .font(.caption.bold())
              .foregroundStyle(Theme.accentText(scheme))
            }
            .padding(12)
            .background(Theme.statusWarning.opacity(0.14), in: RoundedRectangle(cornerRadius: 14))
          }

          if ov.free_exhausted == true && !ov.settings.paid_enabled {
            VStack(alignment: .leading, spacing: 8) {
              Label("免费额度已耗尽，自动调用已暂停", systemImage: "exclamationmark.circle.fill")
                .font(.subheadline.bold())
                .foregroundStyle(Theme.statusWarning)
              Text("只有在你明确同意后，才会在月预算内使用已配置价格的付费模型。")
                .font(.caption)
                .foregroundStyle(.secondary)
              Button("在预算内允许付费调用") {
                confirmEnablePaid = true
              }
              .font(.caption.bold())
              .foregroundStyle(Theme.inkPrimaryText(scheme))
              .padding(.horizontal, 14)
              .padding(.vertical, 8)
              .background(Theme.inkPrimary(scheme), in: Capsule())
              .accessibilityIdentifier("ai-confirm-paid-button")
            }
            .padding(14)
            .frame(maxWidth: .infinity, alignment: .leading)
            .background(Theme.statusWarning.opacity(0.14), in: RoundedRectangle(cornerRadius: 16))
            .accessibilityElement(children: .contain)
            .accessibilityIdentifier("ai-free-exhausted-banner")
          }

          // Master toggles card
          ShiquCard(padding: 0) {
            Toggle(isOn: Binding(
              get: { ov.settings.enabled },
              set: { newVal in Task { await patchSettings(["enabled": newVal]) } }
            )) {
              HStack {
                Text("AI 功能").font(.body)
                Spacer()
                Text(ov.settings.enabled ? "已开启" : "已关闭")
                  .font(.caption)
                  .foregroundStyle(.secondary)
              }
            }
            .tint(Theme.statusHealthy)
            .padding(.horizontal, 16)
            .padding(.vertical, 12)
            .accessibilityIdentifier("ai-master-toggle")

            Divider().padding(.leading, 16)

            Toggle(isOn: Binding(
              get: { ov.settings.paid_enabled },
              set: { newVal in Task { await patchSettings(["paid_enabled": newVal]) } }
            )) {
              HStack {
                Text("允许付费调用").font(.body)
                Spacer()
                Text(ov.settings.paid_enabled ? "已开启" : "关闭")
                  .font(.caption)
                  .foregroundStyle(.secondary)
              }
            }
            .tint(Theme.statusWarning)
            .padding(.horizontal, 16)
            .padding(.vertical, 12)
            .accessibilityIdentifier("ai-paid-toggle")
          }

          // Providers section matching tour-v4.png
          ShiquSectionHeader("模型平台")
          ShiquCard(padding: 0) {
            ForEach(Array(ov.providers.enumerated()), id: \.element.id) { idx, provider in
              NavigationLink {
                AIProviderDetailView(reader: reader, providerID: provider.id, onChange: reload)
              } label: {
                HStack(spacing: 11) {
                  StatusDot(color: providerDotColor(provider))
                  Text(provider.name)
                    .font(.body.weight(.medium))
                    .foregroundStyle(.primary)
                  Spacer()
                  Text(providerRightText(provider))
                    .font(.caption)
                    .foregroundStyle(.secondary)
                  Image(systemName: "chevron.right")
                    .font(.caption.weight(.semibold))
                    .foregroundStyle(Color(uiColor: .tertiaryLabel))
                }
                .padding(.horizontal, 16)
                .padding(.vertical, 14)
                .contentShape(Rectangle())
              }
              .buttonStyle(.plain)
              .accessibilityIdentifier("ai-provider-\(provider.name)")
              Divider().padding(.leading, 36)
            }
            Button {
              showingAddProvider = true
            } label: {
              HStack(spacing: 8) {
                Image(systemName: "plus")
                  .font(.caption.bold())
                Text("添加平台")
                  .font(.body.weight(.medium))
                Spacer()
              }
              .foregroundStyle(Theme.accentText(scheme))
              .padding(.horizontal, 16)
              .padding(.vertical, 14)
              .contentShape(Rectangle())
            }
            .buttonStyle(.plain)
            .accessibilityIdentifier("ai-add-provider")
          }

          // Management links card matching tour-v4.png bottom group
          ShiquCard(padding: 0) {
            NavigationLink {
              AIRoutingPolicyView(reader: reader, onChange: reload)
            } label: {
              menuRow("功能与调度", icon: "slider.horizontal.3")
            }
            .buttonStyle(.plain)
            .accessibilityIdentifier("ai-open-policies")

            Divider().padding(.leading, 50)

            NavigationLink {
              AIBudgetUsageView(reader: reader, overview: ov, onSaved: reload)
            } label: {
              menuRow("预算与用量", icon: "chart.bar", trailing: "¥\(ov.settings.monthly_budget_yuan ?? "10")")
            }
            .buttonStyle(.plain)
            .accessibilityIdentifier("ai-open-budget")

            Divider().padding(.leading, 50)

            NavigationLink {
              AITaskCenterView(reader: reader, onChange: reload)
            } label: {
              let taskTrailing: (String, Color) = {
                if let js = ov.jobs_summary {
                  if js.pending_reconcile > 0 { return ("\(js.pending_reconcile) 待核账", Theme.statusWarning) }
                  if js.queued + js.running > 0 { return ("\(js.queued + js.running) 处理中", .secondary) }
                }
                return ("", .secondary)
              }()
              menuRow("任务中心", icon: "tray.full", trailing: taskTrailing.0, trailingColor: taskTrailing.1)
            }
            .buttonStyle(.plain)
            .accessibilityIdentifier("ai-open-tasks")

            Divider().padding(.leading, 50)

            NavigationLink {
              AIRoutingEventsView(reader: reader)
            } label: {
              let abnormalCount = ov.health?.filter { $0.state != "healthy" }.count ?? 0
              menuRow(
                "切换与健康记录",
                icon: "arrow.triangle.branch",
                trailing: abnormalCount > 0 ? "\(abnormalCount) 异常" : "",
                trailingColor: Theme.statusWarning
              )
            }
            .buttonStyle(.plain)
            .accessibilityIdentifier("ai-open-switches")

            Divider().padding(.leading, 50)

            NavigationLink {
              AILedgerView(reader: reader)
            } label: {
              menuRow(
                "调用账本与核账",
                icon: "list.bullet.rectangle",
                trailing: ov.month.pending_count > 0 ? "\(ov.month.pending_count) 待核账" : "",
                trailingColor: Theme.statusWarning
              )
            }
            .buttonStyle(.plain)
            .accessibilityIdentifier("ai-open-ledger")

            Divider().padding(.leading, 50)

            NavigationLink {
              AIFeedbackListView(reader: reader)
            } label: {
              menuRow("反馈记录", icon: "exclamationmark.bubble")
            }
            .buttonStyle(.plain)
            .accessibilityIdentifier("ai-open-feedback")
          }

          Text("密钥经 HTTPS 加密保存于 NAS，手机不持久化明文。")
            .font(.caption)
            .foregroundStyle(.secondary)
            .padding(.horizontal, 4)
        } else if errorText.isEmpty {
          ProgressView().frame(maxWidth: .infinity).padding(.top, 60)
        }
      }
      .padding(14)
    }
    .background(Theme.pageBackground)
    .navigationTitle("AI 管理")
    .navigationBarTitleDisplayMode(.inline)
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
  @Environment(\.colorScheme) private var scheme

  func reload() async {
    do {
      let list: [AIProviderItem] = try await reader.load("/v1/ai/providers")
      provider = list.first(where: { $0.id == providerID })
      errorText = ""
    } catch {
      errorText = Session.describeNetworkError(error)
    }
  }

  private func actionPill(_ title: String, tint: Color, fill: Color) -> some View {
    Text(title)
      .font(.caption.weight(.medium))
      .foregroundStyle(tint)
      .padding(.horizontal, 10)
      .padding(.vertical, 5)
      .background(fill, in: Capsule())
  }

  var body: some View {
    ScrollView {
      VStack(alignment: .leading, spacing: 14) {
        if !errorText.isEmpty {
          Text(errorText)
            .font(.footnote)
            .foregroundStyle(Theme.statusDanger)
            .padding(12)
            .frame(maxWidth: .infinity, alignment: .leading)
            .background(Theme.statusDanger.opacity(0.1), in: RoundedRectangle(cornerRadius: 12))
        }
        if let p = provider {
          // Card 1: Keys (matches tour-v4.png right screen top card)
          ShiquCard(padding: 0) {
            ForEach(p.keys) { key in
              let boundModels = p.bindings.filter { $0.key_id == key.id }.map(\.model_code)
              VStack(alignment: .leading, spacing: 8) {
                HStack(spacing: 8) {
                  StatusDot(color: key.secret_status == "ready" && key.health_state != "disabled" ? Theme.statusHealthy : Theme.statusWarning)
                  Text("\(key.name) · •••• \(key.secret_fingerprint.uppercased())")
                    .font(.body.weight(.medium))
                  Spacer()
                  Text(key.secret_status == "ready" ? "已加密" : (key.secret_status == "unreadable" ? "需重录" : "缺失"))
                    .font(.caption2.bold())
                    .padding(.horizontal, 8)
                    .padding(.vertical, 3)
                    .background(
                      (key.secret_status == "ready" ? Theme.statusHealthy : Theme.statusWarning).opacity(0.14),
                      in: Capsule()
                    )
                    .foregroundStyle(key.secret_status == "ready" ? Theme.statusHealthy : Theme.statusWarning)
                }
                Text("版本 v\(key.key_version)\(key.quota_group.isEmpty ? "" : " · 共享组 \(key.quota_group)") · \(boundModels.isEmpty ? "暂未关联模型" : "已关联 \(boundModels.joined(separator: "、"))")")
                  .font(.caption2)
                  .foregroundStyle(.secondary)
                if let hs = key.health_state, hs != "healthy" {
                  Text(hs == "disabled" ? "密钥已停用：\(key.reason_message ?? "")" : "冷却中（剩 \(key.cooldown_remaining_sec ?? 0)s）")
                    .font(.caption2)
                    .foregroundStyle(hs == "disabled" ? Theme.statusDanger : Theme.statusWarning)
                }
                if (key.today_requests ?? 0) > 0 {
                  Text("今日调用 \(key.today_requests ?? 0) 次 · \(key.today_tokens ?? 0) Tokens")
                    .font(.caption2)
                    .foregroundStyle(.secondary)
                }
                HStack(spacing: 8) {
                  Button { activeSheet = .replaceKey(key) } label: {
                    actionPill("替换密钥", tint: .primary, fill: Color.primary.opacity(0.07))
                  }
                  .buttonStyle(.plain)
                  .accessibilityIdentifier("ai-key-replace-\(key.name)")
                  if !p.models.isEmpty {
                    Button { activeSheet = .addBinding(key.id) } label: {
                      actionPill("关联模型", tint: Theme.accentText(scheme), fill: Theme.tagBackground(scheme))
                    }
                    .buttonStyle(.plain)
                    .accessibilityIdentifier("ai-key-bind-\(key.name)")
                  }
                  Spacer()
                  Button(role: .destructive) { deleteKeyTarget = key } label: {
                    actionPill("删除", tint: Theme.statusDanger, fill: Theme.statusDanger.opacity(0.1))
                  }
                  .buttonStyle(.plain)
                  .accessibilityIdentifier("ai-key-delete-\(key.name)")
                }
              }
              .padding(.horizontal, 16)
              .padding(.vertical, 14)
              Divider().padding(.leading, 16)
            }
            Button { activeSheet = .addKey } label: {
              HStack(spacing: 8) {
                Image(systemName: "plus").font(.caption.bold())
                Text("添加密钥").font(.body.weight(.medium))
                Spacer()
              }
              .foregroundStyle(Theme.accentText(scheme))
              .padding(.horizontal, 16)
              .padding(.vertical, 14)
              .contentShape(Rectangle())
            }
            .buttonStyle(.plain)
            .accessibilityIdentifier("ai-add-key")
          }

          // Card 2: Models & Endpoints
          ShiquSectionHeader("模型与接入点")
          ShiquCard(padding: 0) {
            ForEach(p.models) { model in
              HStack(spacing: 10) {
                StatusDot(color: model.enabled ? Theme.statusHealthy : Theme.statusWarning)
                VStack(alignment: .leading, spacing: 2) {
                  HStack(spacing: 6) {
                    Text(model.model_id).font(.body.weight(.medium))
                    if model.is_endpoint {
                      Text("ep")
                        .font(.caption2.bold())
                        .padding(.horizontal, 6)
                        .padding(.vertical, 1)
                        .background(Color.primary.opacity(0.08), in: Capsule())
                        .foregroundStyle(.secondary)
                    }
                  }
                  Text(tierLabel(model.pricing_tier)).font(.caption2).foregroundStyle(.secondary)
                }
                Spacer()
                Button(role: .destructive) {
                  Task {
                    _ = try? await reader.data("/v1/ai/models/\(model.id)", method: "DELETE")
                    await reload()
                    await onChange()
                  }
                } label: {
                  actionPill("删除", tint: Theme.statusDanger, fill: Theme.statusDanger.opacity(0.1))
                }
                .buttonStyle(.plain)
                .accessibilityIdentifier("ai-model-delete-\(model.model_id)")
              }
              .padding(.horizontal, 16)
              .padding(.vertical, 12)
              Divider().padding(.leading, 36)
            }
            Button { activeSheet = .addModel } label: {
              HStack(spacing: 8) {
                Image(systemName: "plus").font(.caption.bold())
                Text("添加模型 ID / ep").font(.body.weight(.medium))
                Spacer()
              }
              .foregroundStyle(Theme.accentText(scheme))
              .padding(.horizontal, 16)
              .padding(.vertical, 14)
              .contentShape(Rectangle())
            }
            .buttonStyle(.plain)
            .accessibilityIdentifier("ai-add-model")
          }

          // Card 3: Bindings & inline probe
          ShiquSectionHeader("模型关联与探测")
          ShiquCard(padding: 0) {
            ForEach(p.bindings) { binding in
              VStack(alignment: .leading, spacing: 8) {
                HStack(spacing: 10) {
                  StatusDot(color: binding.enabled && binding.health_state != "disabled" ? (binding.health_state == "cooldown" ? Theme.statusWarning : Theme.statusHealthy) : Theme.statusWarning)
                  VStack(alignment: .leading, spacing: 2) {
                    Text("\(binding.key_name) → \(binding.model_code)")
                      .font(.subheadline.weight(.semibold))
                    if let hs = binding.health_state, hs != "healthy" {
                      Text(hs == "disabled" ? "已停用：\(binding.reason_message ?? "")" : "冷却中（剩 \(binding.cooldown_remaining_sec ?? 0)s）")
                        .font(.caption2)
                        .foregroundStyle(hs == "disabled" ? Theme.statusDanger : Theme.statusWarning)
                    } else if (binding.today_requests ?? 0) > 0 {
                      Text("今日调用 \(binding.today_requests ?? 0) 次 · \(binding.today_tokens ?? 0) Tokens")
                        .font(.caption2)
                        .foregroundStyle(.secondary)
                    }
                  }
                  Spacer()
                  if !binding.enabled {
                    Text("已停用")
                      .font(.caption2.bold())
                      .padding(.horizontal, 7)
                      .padding(.vertical, 2)
                      .background(Theme.statusWarning.opacity(0.16), in: Capsule())
                      .foregroundStyle(Theme.statusWarning)
                  }
                  Text("优先级 \(binding.priority)")
                    .font(.caption2)
                    .foregroundStyle(.secondary)
                }

                HStack(spacing: 8) {
                  Button {
                    Task {
                      if let body = try? JSONSerialization.data(withJSONObject: ["enabled": !binding.enabled]) {
                        _ = try? await reader.data("/v1/ai/bindings/\(binding.id)", method: "PATCH", body: body)
                        await reload()
                        await onChange()
                      }
                    }
                  } label: {
                    actionPill(binding.enabled ? "停用" : "启用", tint: .primary, fill: Color.primary.opacity(0.07))
                  }
                  .buttonStyle(.plain)
                  .accessibilityIdentifier("ai-binding-toggle-\(binding.model_code)")

                  Button {
                    activeSheet = .editPriority(binding)
                  } label: {
                    actionPill("改优先级", tint: .primary, fill: Color.primary.opacity(0.07))
                  }
                  .buttonStyle(.plain)
                  .accessibilityIdentifier("ai-binding-priority-\(binding.model_code)")

                  if binding.pricing_tier == "free_verified" {
                    let isProbing = probingBindingIDs.contains(binding.id)
                    Button {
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
                    } label: {
                      actionPill(isProbing ? "探测中…" : "免费探测", tint: Theme.accentText(scheme), fill: Theme.tagBackground(scheme))
                    }
                    .buttonStyle(.plain)
                    .disabled(isProbing)
                    .accessibilityIdentifier("ai-binding-probe-\(binding.model_code)")
                  }

                  Spacer()

                  Button(role: .destructive) {
                    Task {
                      _ = try? await reader.data("/v1/ai/bindings/\(binding.id)", method: "DELETE")
                      await reload()
                      await onChange()
                    }
                  } label: {
                    actionPill("移除", tint: Theme.statusDanger, fill: Theme.statusDanger.opacity(0.1))
                  }
                  .buttonStyle(.plain)
                  .accessibilityIdentifier("ai-binding-remove-\(binding.model_code)")
                }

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
                    .foregroundStyle(fb.ok ? Theme.noteForeground(scheme) : Theme.statusDanger)
                    .padding(.horizontal, 10)
                    .padding(.vertical, 8)
                    .frame(maxWidth: .infinity, alignment: .leading)
                    .background(
                      fb.ok ? Theme.noteBackground(scheme) : Theme.statusDanger.opacity(0.1),
                      in: RoundedRectangle(cornerRadius: 10)
                    )
                    .fixedSize(horizontal: false, vertical: true)
                    .accessibilityIdentifier("ai-binding-probe-result-\(binding.model_code)")
                }
              }
              .padding(.horizontal, 16)
              .padding(.vertical, 12)
              Divider().padding(.leading, 16)
            }
            if !p.keys.isEmpty && !p.models.isEmpty {
              Button { activeSheet = .addBinding(nil) } label: {
                HStack(spacing: 8) {
                  Image(systemName: "plus").font(.caption.bold())
                  Text("新增关联（单密钥多选模型）").font(.body.weight(.medium))
                  Spacer()
                }
                .foregroundStyle(Theme.accentText(scheme))
                .padding(.horizontal, 16)
                .padding(.vertical, 14)
                .contentShape(Rectangle())
              }
              .buttonStyle(.plain)
              .accessibilityIdentifier("ai-add-binding")
            } else if p.bindings.isEmpty {
              Text("请先添加密钥和模型后再关联")
                .font(.caption)
                .foregroundStyle(.secondary)
                .padding(16)
            }
          }

          // Card 4: Provider meta
          ShiquSectionHeader("平台信息")
          ShiquCard {
            VStack(alignment: .leading, spacing: 8) {
              Text(kindLabel(p.kind)).font(.subheadline.bold())
              Text(p.base_url).font(.caption).foregroundStyle(.secondary)
              Text("余额查询：未知（平台未提供查询接口）").font(.caption).foregroundStyle(.secondary)
              if let hs = p.health_state, hs != "healthy" {
                Text(hs == "disabled" ? "健康状态：已停用（\(p.reason_message ?? "")）" : "健康状态：冷却中（剩 \(p.cooldown_remaining_sec ?? 0)s）")
                  .font(.caption)
                  .foregroundStyle(hs == "disabled" ? Theme.statusDanger : Theme.statusWarning)
              }
              Divider().padding(.vertical, 4)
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
              .tint(Theme.statusHealthy)
            }
          }
        }
      }
      .padding(14)
    }
    .background(Theme.pageBackground)
    .navigationTitle(provider?.name ?? "平台详情")
    .navigationBarTitleDisplayMode(.inline)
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
        Toggle("这是 Endpoint ID (ep)", isOn: $isEndpoint).tint(Theme.statusHealthy)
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
    ScrollView {
      VStack(alignment: .leading, spacing: 12) {
        if !errorText.isEmpty {
          Text(errorText)
            .font(.footnote)
            .foregroundStyle(Theme.statusDanger)
            .padding(12)
            .frame(maxWidth: .infinity, alignment: .leading)
            .background(Theme.statusDanger.opacity(0.1), in: RoundedRectangle(cornerRadius: 12))
        }
        if items.isEmpty {
          ShiquCard {
            Text("本月暂无调用记录")
              .font(.subheadline)
              .foregroundStyle(.secondary)
              .frame(maxWidth: .infinity, alignment: .center)
              .padding(.vertical, 24)
          }
        } else {
          ShiquCard(padding: 0) {
            ForEach(Array(items.enumerated()), id: \.element.id) { idx, row in
              VStack(alignment: .leading, spacing: 5) {
                HStack(spacing: 8) {
                  StatusDot(
                    color: row.status == "pending_reconcile" ? Theme.statusWarning : (row.status == "released" ? .gray : Theme.statusHealthy),
                    size: 8
                  )
                  Text(row.model_id).font(.subheadline.bold())
                  Spacer()
                  Text(row.status)
                    .font(.caption2.bold())
                    .padding(.horizontal, 7)
                    .padding(.vertical, 2)
                    .background(
                      (row.status == "pending_reconcile" ? Theme.statusWarning : Color.secondary).opacity(0.14),
                      in: Capsule()
                    )
                    .foregroundStyle(row.status == "pending_reconcile" ? Theme.statusWarning : Color.secondary)
                }
                Text("预留 \(formatMicroYuanExact(row.reserved_micro_yuan)) · 实付 \(formatMicroYuanExact(row.actual_micro_yuan)) · Tokens \(row.input_tokens + row.output_tokens + row.reasoning_tokens)")
                  .font(.caption)
                  .foregroundStyle(.secondary)
                if row.status == "pending_reconcile" {
                  Button("人工核账") {
                    actualYuan = String(format: "%.4f", Double(row.reserved_micro_yuan) / 1_000_000.0)
                    reconcileTarget = row
                  }
                  .font(.caption.bold())
                  .foregroundStyle(Theme.statusWarning)
                  .padding(.top, 2)
                }
              }
              .padding(.horizontal, 16)
              .padding(.vertical, 12)
              if idx < items.count - 1 {
                Divider().padding(.leading, 16)
              }
            }
          }
        }
      }
      .padding(14)
    }
    .background(Theme.pageBackground)
    .navigationTitle("调用账本")
    .navigationBarTitleDisplayMode(.inline)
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
