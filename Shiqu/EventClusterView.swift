import SwiftUI

struct EventClusterView: View {
  let reader: Reader
  @ObservedObject var store: LibraryStore
  let initialCluster: EventClusterInfo
  @State private var cluster: EventClusterInfo?
  @State private var busy = false
  @State private var message = ""
  @State private var isError = false
  @State private var openedURL: PresentedURL?
  @Environment(\.colorScheme) private var scheme
  @Environment(\.dismiss) private var dismiss

  private var activeCluster: EventClusterInfo {
    cluster ?? initialCluster
  }

  private func isHTTP(_ raw: String?) -> URL? {
    guard let raw, let url = URL(string: raw),
      let s = url.scheme?.lowercased(), s == "http" || s == "https"
    else { return nil }
    return url
  }

  private func reload() async {
    if let loaded: EventClusterInfo = try? await reader.load("/v1/events/\(initialCluster.cluster_id)") {
      cluster = loaded
    }
  }

  private func splitAll() async {
    busy = true
    defer { busy = false }
    isError = false
    message = ""
    do {
      let body = try JSONSerialization.data(withJSONObject: [:] as [String: Any])
      _ = try await reader.data("/v1/events/\(activeCluster.cluster_id)/split", method: "POST", body: body)
      store.notifyEventsChanged()
      dismiss()
    } catch {
      isError = true
      message = Session.describeNetworkError(error)
    }
  }

  var body: some View {
    let info = activeCluster
    List {
      Section {
        VStack(alignment: .leading, spacing: 8) {
          HStack(spacing: 8) {
            Text(info.method == "ai" ? "AI 事件聚合" : "同链接聚合")
              .font(.caption2.bold())
              .foregroundStyle(Theme.eventForeground(scheme))
              .padding(.horizontal, 8)
              .padding(.vertical, 3)
              .background(Theme.eventBackground(scheme), in: Capsule())
            Text("\(info.member_count) 个来源 · \(info.window_hours ?? 72)h 窗口")
              .font(.caption)
              .foregroundStyle(.secondary)
          }
          Text(info.title)
            .font(.system(.title3, design: .serif, weight: .bold))
          if !info.summary.isEmpty {
            Text(info.summary)
              .font(.subheadline)
              .foregroundStyle(.secondary)
          }
        }
        .padding(.vertical, 4)
      }

      Section("不同来源与观点") {
        ForEach(info.members) { member in
          let isSaved = store.savedOverrides[member.post_id] ?? (member.saved ?? false)
          let isRead = store.readIDs.contains(member.post_id) || member.read_at != nil
          VStack(alignment: .leading, spacing: 8) {
            NavigationLink {
              Detail(reader: reader, store: store, id: member.post_id, scene: "event")
            } label: {
              VStack(alignment: .leading, spacing: 6) {
                HStack(spacing: 8) {
                  Text(member.angle)
                    .font(.caption2.bold())
                    .foregroundStyle(Theme.tagForeground(scheme))
                    .padding(.horizontal, 8)
                    .padding(.vertical, 3)
                    .background(Theme.tagBackground(scheme), in: Capsule())
                  Text(member.source)
                    .font(.caption)
                    .foregroundStyle(.secondary)
                  if isRead {
                    Text("已读")
                      .font(.caption2)
                      .foregroundStyle(.secondary)
                  }
                  Spacer()
                }
                let translated = store.knownAITitles[member.post_id]?.translated_title ?? member.translated_title
                if let translated, !translated.isEmpty {
                  TranslatedListTitle(text: translated, isTranslated: true, lineLimit: 3)
                } else {
                  Text(member.title)
                    .font(.headline)
                    .foregroundStyle(.primary)
                    .multilineTextAlignment(.leading)
                }
              }
            }
            HStack(spacing: 16) {
              if let raw = member.link, let url = isHTTP(raw) {
                Button("查看原文") { openedURL = PresentedURL(url: url) }
                  .font(.caption)
                  .foregroundStyle(Theme.accentText(scheme))
              }
              if let raw = member.discussion_url, let url = isHTTP(raw) {
                Button("原讨论") { openedURL = PresentedURL(url: url) }
                  .font(.caption)
                  .foregroundStyle(Theme.accentText(scheme))
              }
              Spacer()
              Button {
                store.setSaved(member.post_id, value: !isSaved)
              } label: {
                Label(isSaved ? "已收藏" : "收藏", systemImage: isSaved ? "bookmark.fill" : "bookmark")
                  .font(.caption.bold())
                  .foregroundStyle(isSaved ? Color.orange : Color.secondary)
              }
              .buttonStyle(.borderless)
              .accessibilityIdentifier("event-member-save-\(member.post_id)")
            }
          }
          .padding(.vertical, 4)
          .accessibilityElement(children: .contain)
          .accessibilityIdentifier("event-member-\(member.post_id)")
        }
      }

      Section {
        Button {
          Task { await splitAll() }
        } label: {
          HStack {
            Spacer()
            if busy { ProgressView().controlSize(.small) }
            Text("拆开这组报道")
              .font(.headline)
            Spacer()
          }
          .padding(.vertical, 6)
        }
        .buttonStyle(.borderedProminent)
        .tint(Theme.inkPrimary(scheme))
        .foregroundStyle(Theme.inkPrimaryText(scheme))
        .disabled(busy)
        .accessibilityIdentifier("event-split-button")

        Text("拆开后将在推荐和最新中分别展示，并记住本次纠正，重跑聚合也不会重新合并；已收藏和已读状态完整保留。")
          .font(.caption)
          .foregroundStyle(.secondary)
      }

      if !message.isEmpty {
        Section {
          Text(message)
            .font(.footnote)
            .foregroundStyle(isError ? Theme.statusWarning : .secondary)
        }
      }
    }
    .navigationTitle("事件聚合")
    .navigationBarTitleDisplayMode(.inline)
    .sheet(item: $openedURL) { item in SafariSheet(url: item.url) }
    .task { await reload() }
  }
}
