import SwiftUI

struct AIRoutingPolicyItem: Decodable, Identifiable {
  let feature: String
  let mode: String
  let primary_binding_id: Int?
  let fallback_binding_ids: [Int]
  let updated_at: Int
  let effective_model: AINextModel?

  var id: String { feature }
}

struct AIHealthItem: Decodable, Identifiable {
  let scope_type: String
  let scope_id: String
  let state: String
  let cooldown_until: Int?
  let cooldown_remaining_sec: Int?
  let reason_code: String
  let reason_message: String
  let consecutive_failures: Int
  let updated_at: Int

  var id: String { "\(scope_type):\(scope_id)" }
}

struct AIRoutingEventItem: Decodable, Identifiable {
  let id: Int
  let job_id: Int?
  let task_type: String
  let attempt_no: Int
  let from_binding_id: Int?
  let from_label: String
  let to_binding_id: Int?
  let to_label: String
  let action: String
  let reason_code: String
  let reason_message: String
  let created_at: Int
}

struct AIJobsSummary: Decodable {
  let queued: Int
  let running: Int
  let succeeded: Int
  let failed: Int
  let cancelled: Int
  let pending_reconcile: Int
  let total: Int
}

struct AIJobItem: Decodable, Identifiable {
  let id: Int
  let post_id: Int?
  let post_title: String
  let task_type: String
  let target_lang: String
  let status: String
  let priority: Int
  let is_interactive: Bool
  let attempts: Int
  let max_attempts: Int
  let total_segments: Int
  let completed_segments: Int
  let last_provider_name: String
  let last_model_id: String
  let error_code: String
  let error_message: String
  let safe_to_retry: Bool
  let created_at: Int
  let updated_at: Int
}

struct AIJobsListResponse: Decodable {
  let items: [AIJobItem]
  let summary: AIJobsSummary
  let background_paused: Bool
}

private struct RetrySafeResponse: Decodable {
  let ok: Bool
  let retried: Int
  let skipped_pending_reconcile: Int
  let skipped_unsafe: Int
}

private func featureLabel(_ feature: String) -> String {
  switch feature {
  case "translate": return "翻译"
  case "summary": return "摘要"
  case "score": return "评分"
  case "comments": return "评论"
  case "events": return "事件聚合"
  case "edition": return "每日精选"
  default: return feature
  }
}

private func policyModeLabel(_ mode: String) -> String {
  switch mode {
  case "auto": return "自动"
  case "pinned": return "指定主备"
  case "no_fallback": return "禁止切换"
  case "disabled": return "关闭"
  default: return mode
  }
}

private func jobStatusLabel(_ status: String) -> String {
  switch status {
  case "queued": return "等待中"
  case "running": return "执行中"
  case "succeeded": return "已完成"
  case "failed": return "失败"
  case "cancelled": return "已取消"
  case "pending_reconcile": return "待核账"
  default: return status
  }
}

private func jobStatusColor(_ status: String) -> Color {
  switch status {
  case "running": return Color(red: 0.16, green: 0.48, blue: 0.67)
  case "queued": return .secondary
  case "succeeded": return Theme.statusHealthy
  case "failed": return Theme.statusDanger
  case "pending_reconcile": return Theme.statusWarning
  case "cancelled": return .gray
  default: return .secondary
  }
}

private struct BindingOption: Identifiable {
  let id: Int
  let label: String
}

private func collectBindingOptions(_ providers: [AIProviderItem]) -> [BindingOption] {
  var result: [BindingOption] = []
  for p in providers {
    for b in p.bindings {
      result.append(BindingOption(id: b.id, label: "\(p.name) · \(b.key_name) → \(b.model_code)"))
    }
  }
  return result
}

struct AIRoutingPolicyView: View {
  let reader: Reader
  let onChange: () async -> Void
  @State private var policies: [AIRoutingPolicyItem] = []
  @State private var options: [BindingOption] = []
  @State private var errorText = ""
  @State private var editing: AIRoutingPolicyItem?
  @Environment(\.colorScheme) private var scheme

  func reload() async {
    do {
      let pol: [AIRoutingPolicyItem] = try await reader.load("/v1/ai/policies")
      let provs: [AIProviderItem] = try await reader.load("/v1/ai/providers")
      policies = pol
      options = collectBindingOptions(provs)
      errorText = ""
    } catch {
      errorText = Session.describeNetworkError(error)
    }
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
        Text("可按功能独立控制自动切换、指定主备、禁止切换或关闭。关闭或总开关关闭时不会发起任何新请求。")
          .font(.caption)
          .foregroundStyle(Theme.noteForeground(scheme))
          .padding(12)
          .frame(maxWidth: .infinity, alignment: .leading)
          .background(Theme.noteBackground(scheme), in: RoundedRectangle(cornerRadius: 12))

        ShiquSectionHeader("功能调度策略")
        ShiquCard(padding: 0) {
          ForEach(Array(policies.enumerated()), id: \.element.id) { idx, item in
            Button {
              editing = item
            } label: {
              VStack(alignment: .leading, spacing: 5) {
                HStack(spacing: 9) {
                  StatusDot(color: item.mode == "disabled" ? .gray : (item.effective_model != nil ? Theme.statusHealthy : Theme.statusWarning))
                  Text(featureLabel(item.feature))
                    .font(.body.weight(.medium))
                    .foregroundStyle(.primary)
                  Spacer()
                  Text(policyModeLabel(item.mode))
                    .font(.caption2.bold())
                    .padding(.horizontal, 9)
                    .padding(.vertical, 3)
                    .background(
                      item.mode == "disabled" ? Color.primary.opacity(0.08) : Theme.tagBackground(scheme),
                      in: Capsule()
                    )
                    .foregroundStyle(item.mode == "disabled" ? Color.secondary : Theme.tagForeground(scheme))
                  Image(systemName: "chevron.right")
                    .font(.caption.weight(.semibold))
                    .foregroundStyle(Color(uiColor: .tertiaryLabel))
                }
                if let eff = item.effective_model {
                  Text("当前生效：\(eff.provider_name) · \(eff.model_id)")
                    .font(.caption)
                    .foregroundStyle(Theme.statusHealthy)
                    .padding(.leading, 18)
                } else {
                  Text(item.mode == "disabled" ? "该功能已关闭 AI 调度" : "当前无可用模型配置")
                    .font(.caption)
                    .foregroundStyle(.secondary)
                    .padding(.leading, 18)
                }
              }
              .padding(.horizontal, 16)
              .padding(.vertical, 13)
              .contentShape(Rectangle())
            }
            .buttonStyle(.plain)
            .accessibilityIdentifier("ai-policy-\(item.feature)")
            if idx < policies.count - 1 {
              Divider().padding(.leading, 34)
            }
          }
        }
      }
      .padding(14)
    }
    .background(Theme.pageBackground)
    .navigationTitle("功能与调度")
    .navigationBarTitleDisplayMode(.inline)
    .task { await reload() }
    .sheet(item: $editing) { item in
      PolicyEditSheet(reader: reader, policy: item, options: options) {
        editing = nil
        Task {
          await reload()
          await onChange()
        }
      }
    }
  }
}

private struct PolicyEditSheet: View {
  let reader: Reader
  let policy: AIRoutingPolicyItem
  let options: [BindingOption]
  let onDone: () -> Void
  @Environment(\.dismiss) private var dismiss
  @State private var mode: String
  @State private var primaryID: Int
  @State private var fallbackIDs: Set<Int>
  @State private var errorText = ""
  @State private var saving = false

  init(reader: Reader, policy: AIRoutingPolicyItem, options: [BindingOption], onDone: @escaping () -> Void) {
    self.reader = reader
    self.policy = policy
    self.options = options
    self.onDone = onDone
    _mode = State(initialValue: policy.mode)
    _primaryID = State(initialValue: policy.primary_binding_id ?? 0)
    _fallbackIDs = State(initialValue: Set(policy.fallback_binding_ids))
  }

  var body: some View {
    NavigationStack {
      Form {
        Section("调度模式") {
          Picker("模式", selection: $mode) {
            Text("自动（免费优先）").tag("auto")
            Text("指定主备").tag("pinned")
            Text("禁止切换（仅主模型）").tag("no_fallback")
            Text("关闭此功能").tag("disabled")
          }
          .accessibilityIdentifier("ai-policy-mode-picker")
        }
        if mode == "pinned" || mode == "no_fallback" {
          Section("主模型") {
            Picker("主关联", selection: $primaryID) {
              Text("未指定（按优先级）").tag(0)
              ForEach(options) { opt in
                Text(opt.label).tag(opt.id)
              }
            }
          }
        }
        if mode == "pinned" {
          Section("备用模型（按顺序尝试）") {
            ForEach(options.filter { $0.id != primaryID }) { opt in
              let selected = fallbackIDs.contains(opt.id)
              Button {
                if selected {
                  fallbackIDs.remove(opt.id)
                } else {
                  fallbackIDs.insert(opt.id)
                }
              } label: {
                HStack {
                  Image(systemName: selected ? "checkmark.circle.fill" : "circle")
                    .foregroundStyle(selected ? Color.accentColor : Color.secondary)
                  Text(opt.label).foregroundStyle(.primary).font(.subheadline)
                }
              }
              .buttonStyle(.borderless)
            }
          }
        }
        if !errorText.isEmpty {
          Section {
            Text(errorText).foregroundStyle(.red).font(.footnote)
          }
        }
      }
      .navigationTitle("\(featureLabel(policy.feature))调度")
      .toolbar {
        ToolbarItem(placement: .cancellationAction) { Button("取消") { dismiss() } }
        ToolbarItem(placement: .confirmationAction) {
          Button(saving ? "保存中…" : "保存") {
            saving = true
            Task {
              defer { saving = false }
              do {
                var bodyObj: [String: Any] = [
                  "mode": mode,
                  "fallback_binding_ids": fallbackIDs.filter { $0 != primaryID }.sorted(),
                ]
                bodyObj["primary_binding_id"] = primaryID == 0 ? NSNull() : primaryID
                let data = try JSONSerialization.data(withJSONObject: bodyObj)
                _ = try await reader.data("/v1/ai/policies/\(policy.feature)", method: "PUT", body: data)
                onDone()
              } catch {
                errorText = Session.describeNetworkError(error)
              }
            }
          }
          .disabled(saving)
          .accessibilityIdentifier("ai-policy-save")
        }
      }
    }
  }
}

struct AIRoutingEventsView: View {
  let reader: Reader
  @State private var health: [AIHealthItem] = []
  @State private var events: [AIRoutingEventItem] = []
  @State private var errorText = ""
  @Environment(\.colorScheme) private var scheme

  func reload() async {
    do {
      let h: [AIHealthItem] = try await reader.load("/v1/ai/health")
      let e: [AIRoutingEventItem] = try await reader.load("/v1/ai/routing-events?limit=50")
      health = h
      events = e
      errorText = ""
    } catch {
      errorText = Session.describeNetworkError(error)
    }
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

        ShiquSectionHeader("健康与冷却状态")
        let abnormal = health.filter { $0.state != "healthy" }
        if abnormal.isEmpty {
          ShiquCard {
            HStack(spacing: 8) {
              StatusDot(color: Theme.statusHealthy)
              Text("所有平台、密钥和关联均为健康状态")
                .font(.subheadline)
                .foregroundStyle(.secondary)
            }
          }
        } else {
          ShiquCard(padding: 0) {
            ForEach(Array(abnormal.enumerated()), id: \.element.id) { idx, item in
              VStack(alignment: .leading, spacing: 4) {
                HStack(spacing: 8) {
                  StatusDot(color: item.state == "disabled" ? Theme.statusDanger : Theme.statusWarning)
                  Text("\(item.scope_type): \(item.scope_id)").font(.subheadline.bold())
                  Spacer()
                  Text(item.state == "disabled" ? "已停用" : "冷却中")
                    .font(.caption2.bold())
                    .padding(.horizontal, 7)
                    .padding(.vertical, 2)
                    .background(
                      (item.state == "disabled" ? Theme.statusDanger : Theme.statusWarning).opacity(0.14),
                      in: Capsule()
                    )
                    .foregroundStyle(item.state == "disabled" ? Theme.statusDanger : Theme.statusWarning)
                }
                if !item.reason_message.isEmpty {
                  Text(item.reason_message).font(.caption).foregroundStyle(.secondary)
                }
                if let rem = item.cooldown_remaining_sec, rem > 0 {
                  Text("剩余冷却约 \(rem) 秒").font(.caption2).foregroundStyle(.secondary)
                }
              }
              .padding(.horizontal, 16)
              .padding(.vertical, 12)
              if idx < abnormal.count - 1 {
                Divider().padding(.leading, 16)
              }
            }
          }
          Button {
            Task {
              let data = try? JSONSerialization.data(withJSONObject: [:] as [String: String])
              _ = try? await reader.data("/v1/ai/health/reset", method: "POST", body: data)
              await reload()
            }
          } label: {
            Text("重置全部冷却与停用状态")
              .font(.subheadline.bold())
              .foregroundStyle(Theme.inkPrimaryText(scheme))
              .frame(maxWidth: .infinity)
              .padding(.vertical, 13)
              .background(Theme.inkPrimary(scheme), in: RoundedRectangle(cornerRadius: 14, style: .continuous))
          }
          .accessibilityIdentifier("ai-health-reset-all")
        }

        ShiquSectionHeader("最近切换与故障记录")
        if events.isEmpty {
          ShiquCard {
            Text("暂无切换记录")
              .font(.subheadline)
              .foregroundStyle(.secondary)
              .frame(maxWidth: .infinity, alignment: .center)
              .padding(.vertical, 16)
          }
        } else {
          VStack(spacing: 10) {
            ForEach(events) { ev in
              VStack(alignment: .leading, spacing: 4) {
                HStack {
                  Text(ev.action).font(.caption.bold())
                  Text("· \(ev.task_type) #\(ev.attempt_no)").font(.caption)
                  Spacer()
                  Text(Date(timeIntervalSince1970: Double(ev.created_at)), format: .dateTime.hour().minute().second())
                    .font(.caption2)
                }
                if !ev.from_label.isEmpty || !ev.to_label.isEmpty {
                  Text("\(ev.from_label.isEmpty ? "—" : ev.from_label) → \(ev.to_label.isEmpty ? "终止" : ev.to_label)")
                    .font(.caption2.weight(.medium))
                }
                if !ev.reason_message.isEmpty {
                  Text(ev.reason_message).font(.caption2).opacity(0.85)
                }
              }
              .foregroundStyle(Theme.noteForeground(scheme))
              .padding(12)
              .frame(maxWidth: .infinity, alignment: .leading)
              .background(Theme.noteBackground(scheme), in: RoundedRectangle(cornerRadius: 12))
            }
          }
        }
      }
      .padding(14)
    }
    .background(Theme.pageBackground)
    .navigationTitle("切换与健康记录")
    .navigationBarTitleDisplayMode(.inline)
    .task { await reload() }
  }
}

struct AITaskCenterView: View {
  let reader: Reader
  let onChange: () async -> Void
  @State private var data: AIJobsListResponse?
  @State private var filterStatus: String = "all"
  @State private var errorText = ""
  @State private var noticeText = ""
  @State private var busy = false
  @Environment(\.colorScheme) private var scheme

  func reload() async {
    do {
      let path = filterStatus == "all" ? "/v1/ai/jobs?limit=100" : "/v1/ai/jobs?status=\(filterStatus)&limit=100"
      data = try await reader.load(path)
      errorText = ""
    } catch {
      errorText = Session.describeNetworkError(error)
    }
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
        if !noticeText.isEmpty {
          Text(noticeText)
            .font(.footnote)
            .foregroundStyle(Theme.noteForeground(scheme))
            .padding(12)
            .frame(maxWidth: .infinity, alignment: .leading)
            .background(Theme.noteBackground(scheme), in: RoundedRectangle(cornerRadius: 12))
            .accessibilityIdentifier("ai-tasks-notice")
        }

        if let d = data {
          ShiquSectionHeader("状态统计")
          ShiquCard {
            LazyVGrid(columns: [GridItem(.flexible()), GridItem(.flexible()), GridItem(.flexible())], spacing: 8) {
              statTile("等待中", d.summary.queued, .secondary, "queued")
              statTile("执行中", d.summary.running, Color(red: 0.16, green: 0.48, blue: 0.67), "running")
              statTile("已完成", d.summary.succeeded, Theme.statusHealthy, "succeeded")
              statTile("失败", d.summary.failed, Theme.statusDanger, "failed")
              statTile("已取消", d.summary.cancelled, .gray, "cancelled")
              statTile("待核账", d.summary.pending_reconcile, Theme.statusWarning, "pending_reconcile")
            }
            if filterStatus != "all" {
              Button("查看全部状态（共 \(d.summary.total) 项）") {
                filterStatus = "all"
                Task { await reload() }
              }
              .font(.caption.bold())
              .foregroundStyle(Theme.accentText(scheme))
              .padding(.top, 10)
            }
          }

          ShiquSectionHeader("队列控制")
          ShiquCard(padding: 12) {
            VStack(spacing: 10) {
              Button {
                busy = true
                Task {
                  defer { busy = false }
                  do {
                    let endpoint = d.background_paused ? "/v1/ai/jobs/resume" : "/v1/ai/jobs/pause"
                    _ = try await reader.data(endpoint, method: "POST")
                    noticeText = d.background_paused ? "已恢复后台任务处理" : "已暂停后台任务，主动请求仍优先处理"
                    await reload()
                    await onChange()
                  } catch {
                    errorText = Session.describeNetworkError(error)
                  }
                }
              } label: {
                Label(
                  d.background_paused ? "恢复后台任务" : "暂停后台任务（主动请求仍可处理）",
                  systemImage: d.background_paused ? "play.circle.fill" : "pause.circle.fill"
                )
                .font(.subheadline.bold())
                .foregroundStyle(d.background_paused ? Color.white : Theme.aiTrayPrimary(scheme))
                .frame(maxWidth: .infinity)
                .padding(.vertical, 12)
                .background(
                  d.background_paused ? Theme.statusHealthy : Theme.aiTrayBackground(scheme),
                  in: RoundedRectangle(cornerRadius: 12, style: .continuous)
                )
              }
              .disabled(busy)
              .accessibilityIdentifier("ai-tasks-pause-toggle")

              Button {
                busy = true
                Task {
                  defer { busy = false }
                  do {
                    let raw = try await reader.data("/v1/ai/jobs/retry-safe", method: "POST")
                    if let resp = try? JSONDecoder().decode(RetrySafeResponse.self, from: raw) {
                      noticeText = "已重试 \(resp.retried) 项安全任务；跳过待核账 \(resp.skipped_pending_reconcile) 项，不可重试 \(resp.skipped_unsafe) 项"
                    }
                    await reload()
                    await onChange()
                  } catch {
                    errorText = Session.describeNetworkError(error)
                  }
                }
              } label: {
                Label("批量重试安全失败项", systemImage: "arrow.clockwise")
                  .font(.subheadline.bold())
                  .foregroundStyle(Theme.inkPrimaryText(scheme))
                  .frame(maxWidth: .infinity)
                  .padding(.vertical, 12)
                  .background(Theme.inkPrimary(scheme), in: RoundedRectangle(cornerRadius: 12, style: .continuous))
              }
              .disabled(busy)
              .accessibilityIdentifier("ai-tasks-retry-safe")
            }
          }

          ShiquSectionHeader("任务列表")
          if d.items.isEmpty {
            ShiquCard {
              Text("当前筛选下暂无任务")
                .font(.subheadline)
                .foregroundStyle(.secondary)
                .frame(maxWidth: .infinity, alignment: .center)
                .padding(.vertical, 18)
            }
          } else {
            ShiquCard(padding: 0) {
              ForEach(Array(d.items.enumerated()), id: \.element.id) { idx, job in
                VStack(alignment: .leading, spacing: 6) {
                  HStack(spacing: 8) {
                    StatusDot(color: jobStatusColor(job.status), size: 8)
                    Text(job.post_title.isEmpty ? "任务 #\(job.id)" : job.post_title)
                      .font(.subheadline.bold())
                      .lineLimit(1)
                    Spacer()
                    Text(jobStatusLabel(job.status))
                      .font(.caption2.bold())
                      .padding(.horizontal, 7)
                      .padding(.vertical, 2)
                      .background(jobStatusColor(job.status).opacity(0.14), in: Capsule())
                      .foregroundStyle(jobStatusColor(job.status))
                  }
                  HStack(spacing: 8) {
                    Text(job.task_type)
                    if job.is_interactive {
                      Text("优先")
                        .font(.caption2.bold())
                        .foregroundStyle(Theme.accentText(scheme))
                    }
                    Text("分段 \(job.completed_segments)/\(job.total_segments)")
                    Text("尝试 \(job.attempts)/\(job.max_attempts)")
                  }
                  .font(.caption2)
                  .foregroundStyle(.secondary)

                  if job.total_segments > 1 {
                    ProgressView(
                      value: Double(min(job.completed_segments, job.total_segments)),
                      total: Double(max(job.total_segments, 1))
                    )
                    .tint(Theme.brandYellow)
                  }

                  if !job.last_model_id.isEmpty {
                    Text("实际模型：\(job.last_provider_name) · \(job.last_model_id)")
                      .font(.caption2)
                      .foregroundStyle(.secondary)
                  }
                  if !job.error_message.isEmpty {
                    Text(job.error_message)
                      .font(.caption2)
                      .foregroundStyle(job.status == "pending_reconcile" ? Theme.statusWarning : Theme.statusDanger)
                  }
                  if job.status == "pending_reconcile" {
                    Text("待核账 · 禁止直接重发")
                      .font(.caption2.bold())
                      .foregroundStyle(Theme.statusWarning)
                      .accessibilityIdentifier("ai-job-pending-\(job.id)")
                  } else if job.status == "queued" {
                    Button {
                      Task {
                        _ = try? await reader.data("/v1/ai/jobs/\(job.id)/cancel", method: "POST")
                        await reload()
                        await onChange()
                      }
                    } label: {
                      Text("取消等待项")
                        .font(.caption.weight(.medium))
                        .foregroundStyle(Theme.statusDanger)
                        .padding(.horizontal, 10)
                        .padding(.vertical, 4)
                        .background(Theme.statusDanger.opacity(0.1), in: Capsule())
                    }
                    .buttonStyle(.plain)
                    .accessibilityIdentifier("ai-job-cancel-\(job.id)")
                  } else if job.status == "failed" && job.safe_to_retry {
                    Button {
                      Task {
                        _ = try? await reader.data("/v1/ai/jobs/\(job.id)/retry", method: "POST")
                        await reload()
                        await onChange()
                      }
                    } label: {
                      Text("安全重试")
                        .font(.caption.weight(.medium))
                        .foregroundStyle(Theme.accentText(scheme))
                        .padding(.horizontal, 10)
                        .padding(.vertical, 4)
                        .background(Theme.tagBackground(scheme), in: Capsule())
                    }
                    .buttonStyle(.plain)
                    .accessibilityIdentifier("ai-job-retry-\(job.id)")
                  }
                }
                .padding(.horizontal, 16)
                .padding(.vertical, 12)
                if idx < d.items.count - 1 {
                  Divider().padding(.leading, 16)
                }
              }
            }
          }
        } else if errorText.isEmpty {
          ProgressView().frame(maxWidth: .infinity).padding(.top, 60)
        }
      }
      .padding(14)
    }
    .background(Theme.pageBackground)
    .navigationTitle("任务中心")
    .navigationBarTitleDisplayMode(.inline)
    .toolbar {
      ToolbarItem(placement: .topBarTrailing) {
        Button { Task { await reload() } } label: { Image(systemName: "arrow.clockwise") }
      }
    }
    .task { await reload() }
  }

  private func statTile(_ label: String, _ count: Int, _ color: Color, _ status: String) -> some View {
    let selected = filterStatus == status
    return Button {
      filterStatus = selected ? "all" : status
      Task { await reload() }
    } label: {
      VStack(spacing: 3) {
        Text("\(count)")
          .font(.headline.bold())
          .monospacedDigit()
          .foregroundStyle(selected ? Theme.aiTrayPrimary(scheme) : color)
        Text(label)
          .font(.caption2)
          .foregroundStyle(selected ? Theme.aiTraySecondary(scheme) : .secondary)
      }
      .frame(maxWidth: .infinity)
      .padding(.vertical, 9)
      .background(
        selected ? Theme.aiTrayBackground(scheme) : Color(uiColor: .tertiarySystemGroupedBackground),
        in: RoundedRectangle(cornerRadius: 12, style: .continuous)
      )
    }
    .buttonStyle(.plain)
    .accessibilityIdentifier("ai-task-stat-\(status)")
  }
}
