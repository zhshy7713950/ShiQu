import SafariServices
import SwiftUI

struct SafariSheet: UIViewControllerRepresentable {
  let url: URL

  func makeUIViewController(context: Context) -> SFSafariViewController {
    let config = SFSafariViewController.Configuration()
    config.entersReaderIfAvailable = false
    let vc = SFSafariViewController(url: url, configuration: config)
    vc.dismissButtonStyle = .close
    return vc
  }

  func updateUIViewController(_ uiViewController: SFSafariViewController, context: Context) {}
}

struct PresentedURL: Identifiable {
  let id = UUID()
  let url: URL
}

struct Byline: View {
  let post: Post
  var body: some View {
    HStack {
      Text(post.link != nil ? "🪐" : post.image == nil ? "🐳" : "⛵️").font(.title2)
        .frame(width: 38, height: 38).background(.cyan.opacity(0.16), in: Circle())
      VStack(alignment: .leading, spacing: 3) {
        Text(post.author).font(.subheadline.bold())
        Text("\(post.source) · \(post.date.formatted(.relative(presentation:.numeric)))")
          .font(.caption).foregroundStyle(.secondary)
      }
      Spacer()
    }
  }
}

struct Cover: View {
  let reader: Reader
  let post: Post
  let height: CGFloat
  var onMissing: (() -> Void)? = nil
  @State private var missing = false
  @State private var picture: UIImage?
  var body: some View {
    if let path = post.image {
      Group {
        if let picture {
          Color.clear
            .frame(maxWidth: .infinity)
            .frame(height: height)
            .overlay {
              Image(uiImage: picture)
                .resizable()
                .scaledToFill()
            }
            .clipped()
            .contentShape(Rectangle())
            .accessibilityElement(children: .ignore)
            .accessibilityLabel("文章配图")
            .accessibilityIdentifier("cover")
        } else {
          Color.clear.frame(height: missing ? 0 : height)
        }
      }.task(id: path) {
        guard picture == nil else { return }
        if path.hasPrefix("/v1/"), let bytes = try? await reader.data(path) {
          picture = UIImage(data: bytes)
        }
        if !Task.isCancelled && picture == nil {
          missing = true
          onMissing?()
        }
      }
    }
  }
}

private struct BlockImage: View {
  let reader: Reader
  let path: String
  let alt: String
  @State private var picture: UIImage?
  @State private var missing = false

  var body: some View {
    Group {
      if let picture {
        Image(uiImage: picture)
          .resizable()
          .scaledToFit()
          .clipShape(RoundedRectangle(cornerRadius: 12))
          .accessibilityLabel(alt.isEmpty ? "正文配图" : alt)
      } else if !missing {
        Color.clear.frame(height: 1)
      }
    }
    .task(id: path) {
      guard picture == nil else { return }
      if path.hasPrefix("/v1/"), let bytes = try? await reader.data(path) {
        picture = UIImage(data: bytes)
      }
      if !Task.isCancelled { missing = picture == nil }
    }
  }
}

struct Card: View {
  let reader: Reader
  @ObservedObject var store: LibraryStore
  let post: Post
  @Environment(\.colorScheme) private var scheme
  @Environment(\.dynamicTypeSize) private var dynamicTypeSize

  var body: some View {
    let liked = store.isLiked(post)
    let saved = store.isSaved(post)
    VStack(alignment: .leading, spacing: 10) {
      NavigationLink {
        Detail(reader: reader, store: store, id: post.id)
      } label: {
        VStack(alignment: .leading, spacing: 12) {
          if dynamicTypeSize.isAccessibilitySize {
            VStack(alignment: .leading, spacing: 6) {
              Byline(post: post)
              Text("# " + post.topic).font(.caption.bold())
                .foregroundStyle(Theme.tagForeground(scheme))
                .padding(.horizontal, 10).padding(.vertical, 6)
                .background(Theme.tagBackground(scheme), in: Capsule())
            }
          } else {
            HStack {
              Byline(post: post)
              Text("# " + post.topic).font(.caption.bold())
                .foregroundStyle(Theme.tagForeground(scheme))
                .padding(.horizontal, 10).padding(.vertical, 6)
                .background(Theme.tagBackground(scheme), in: Capsule())
            }
          }
          let fallback = String(post.body.prefix(while: { !$0.isNewline }))
          let preview = post.excerpt.flatMap { $0.isEmpty ? nil : $0 } ?? fallback
          Text(post.title)
            .font(.headline)
            .lineSpacing(4)
            .multilineTextAlignment(.leading)
          if !preview.isEmpty && preview != post.title && !post.title.hasPrefix(preview) {
            Text(preview)
              .font(.subheadline)
              .foregroundStyle(.secondary)
              .lineLimit(3)
              .lineSpacing(4)
              .multilineTextAlignment(.leading)
          }
          Cover(reader: reader, post: post, height: 184).clipShape(RoundedRectangle(cornerRadius: 13))
        }
        .frame(maxWidth: .infinity, alignment: .leading)
        .contentShape(Rectangle())
      }
      .buttonStyle(.plain)
      .accessibilityIdentifier("post-\(post.id)")

      HStack(spacing: 20) {
        Button {
          store.setLiked(post.id, value: !liked)
        } label: {
          HStack(spacing: 5) {
            Image(systemName: liked ? "heart.fill" : "heart")
            Text(liked ? "已喜欢" : "喜欢").font(.caption)
          }
          .foregroundStyle(liked ? Color.red : Color.secondary)
        }
        .buttonStyle(.plain)
        .accessibilityLabel(liked ? "取消喜欢" : "喜欢")
        .accessibilityIdentifier("like-\(post.id)")

        if let replies = post.reply_count {
          HStack(spacing: 4) {
            Image(systemName: "bubble.left")
            Text("\(replies)").font(.caption)
          }
          .foregroundStyle(.secondary)
          .accessibilityIdentifier("replies-\(post.id)")
        } else if post.post_kind == "discussion" {
          Text("讨论").font(.caption).foregroundStyle(.secondary)
        }

        Spacer()

        Button {
          store.setSaved(post.id, value: !saved)
        } label: {
          Image(systemName: saved ? "bookmark.fill" : "bookmark")
            .foregroundStyle(saved ? Color.orange : Color.secondary)
            .frame(minWidth: 44, minHeight: 36)
        }
        .buttonStyle(.plain)
        .accessibilityLabel(saved ? "取消收藏" : "收藏文章")
        .accessibilityIdentifier("save-\(post.id)")
      }
      .font(.subheadline)
      .padding(.top, 2)
    }
    .padding(16)
    .background(
      Color(uiColor: .secondarySystemGroupedBackground), in: RoundedRectangle(cornerRadius: 20))
  }
}

private enum SwipeBackState: Equatable {
  case idle
  case rejected
  case dragging(CGFloat)

  var offset: CGFloat {
    if case .dragging(let x) = self { return x }
    return 0
  }
}

struct Detail: View {
  let reader: Reader
  @ObservedObject var store: LibraryStore
  let id: Int
  @State private var story: Post?
  @State private var failed = false
  @State private var failureReason = ""
  @State private var markedRead = false
  @State private var openedURL: PresentedURL?
  @State private var coverFailed = false
  @GestureState private var swipeBack: SwipeBackState = .idle
  @State private var dismissedOffset: CGFloat? = nil
  @Environment(\.colorScheme) private var scheme
  @Environment(\.dismiss) private var dismiss
  @Environment(\.openURL) private var openExternalURL

  private var swipeBackGesture: some Gesture {
    DragGesture(minimumDistance: 20, coordinateSpace: .global)
      .updating($swipeBack) { value, state, _ in
        let dx = value.translation.width
        let dy = value.translation.height
        switch state {
        case .idle:
          if dx > 0 && dx > abs(dy) * 1.5 {
            state = .dragging(dx)
          } else {
            state = .rejected
          }
        case .dragging:
          state = .dragging(max(0, dx))
        case .rejected:
          break
        }
      }
      .onEnded { value in
        let dx = value.translation.width
        let dy = value.translation.height
        if dx > 0 && dx > abs(dy) * 1.4 && (dx > 80 || value.predictedEndTranslation.width > 160) {
          dismissedOffset = max(0, dx)
          dismiss()
        }
      }
  }

  func fetch() async {
    failed = false
    failureReason = ""
    coverFailed = false
    do {
      let loaded: Post = try await reader.load("/v1/posts/\(id)")
      story = loaded
      store.ingest([loaded])
      if !markedRead {
        let ok = await store.markRead(id)
        if ok { markedRead = true }
      }
    } catch {
      failed = true
      failureReason = Session.describeNetworkError(error)
    }
  }

  private func isHTTP(_ raw: String?) -> URL? {
    guard let raw, let url = URL(string: raw),
      let s = url.scheme?.lowercased(), s == "http" || s == "https"
    else { return nil }
    return url
  }

  private func openInApp(_ raw: String) {
    if let url = isHTTP(raw) {
      openedURL = PresentedURL(url: url)
    }
  }

  private func summaryLabel(_ post: Post) -> String {
    if post.post_kind == "discussion" { return "社区讨论" }
    switch post.content_kind {
    case "full": return "订阅全文"
    case "extracted": return "已补全正文"
    default:
      if let note = post.content_note, !note.isEmpty { return note }
      return "仅展示摘录"
    }
  }

  var body: some View {
    let showCover = story?.image != nil && !coverFailed
    let horizontalOffset = dismissedOffset ?? swipeBack.offset
    ZStack(alignment: .topLeading) {
      Theme.readerPaper(scheme).ignoresSafeArea()
      ScrollView {
        if let post = story {
          VStack(alignment: .leading, spacing: 0) {
            if showCover {
              Cover(reader: reader, post: post, height: 350) { coverFailed = true }
            } else {
              Text("拾趣").font(.title2.bold()).frame(maxWidth: .infinity, alignment: .trailing)
                .padding(22)
            }
            VStack(alignment: .leading, spacing: 20) {
            let kicker = post.post_kind == "discussion" ? "DISCUSSION" : (post.image == nil ? "READING" : "STORY")
            Text("━━   \(post.topic)   /   \(kicker)")
              .font(.footnote.bold()).foregroundStyle(Theme.accentText(scheme))
            Text(post.title).font(.system(.title, design: .serif, weight: .bold)).lineSpacing(6)
            Byline(post: post)
            let articleURL = isHTTP(post.link)
            let discussionURL = isHTTP(post.discussion_url)
            if articleURL != nil || discussionURL != nil {
              VStack(alignment: .leading, spacing: 8) {
                Text(summaryLabel(post)).font(.subheadline).foregroundStyle(.secondary)
                  .accessibilityIdentifier("content-status")
                HStack(spacing: 16) {
                  if post.post_kind != "discussion", let url = articleURL {
                    Button("查看原文") { openInApp(url.absoluteString) }
                      .fontWeight(.bold)
                      .foregroundStyle(scheme == .dark ? Color.cyan : Color.blue)
                      .accessibilityIdentifier("open-original")
                  }
                  if let dURL = discussionURL {
                    Button("查看原讨论") { openInApp(dURL.absoluteString) }
                      .fontWeight(.bold)
                      .foregroundStyle(Theme.accentText(scheme))
                      .accessibilityIdentifier("open-discussion")
                  }
                  Spacer()
                }
                if let ext = (post.post_kind == "discussion" ? discussionURL : articleURL) ?? discussionURL ?? articleURL {
                  Button("在外部浏览器打开") { openExternalURL(ext) }
                    .font(.caption)
                    .foregroundStyle(.secondary)
                }
              }
            }
            Divider()
            if let blocks = post.blocks, !blocks.isEmpty {
              VStack(alignment: .leading, spacing: 14) {
                ForEach(Array(blocks.enumerated()), id: \.offset) { _, block in
                  switch block.type {
                  case "heading":
                    Text(block.text ?? "")
                      .font(.system(.title3, design: .serif, weight: .bold))
                      .padding(.top, 6)
                  case "list_item":
                    HStack(alignment: .top, spacing: 8) {
                      Text("•").foregroundStyle(Theme.accentText(scheme))
                      Text(block.text ?? "")
                        .font(.system(.body, design: .serif))
                        .lineSpacing(8)
                    }
                  case "image":
                    if let imgURL = block.url {
                      BlockImage(reader: reader, path: imgURL, alt: block.alt ?? "")
                    }
                  default:
                    Text(block.text ?? "")
                      .font(.system(.body, design: .serif))
                      .lineSpacing(9)
                  }
                }
              }.accessibilityIdentifier("body")
            } else {
              Text(post.body).font(.system(.body, design: .serif)).lineSpacing(9)
                .accessibilityIdentifier("body")
            }
            if let discussions = post.discussions,
              discussions.count > 1 || discussions.contains(where: { $0.kind == "discussion" })
            {
              VStack(alignment: .leading, spacing: 10) {
                Divider().padding(.top, 8)
                Text("来源与讨论")
                  .font(.system(.headline, design: .serif, weight: .bold))
                ForEach(Array(discussions.enumerated()), id: \.offset) { _, entry in
                  Button {
                    openInApp(entry.url)
                  } label: {
                    HStack {
                      Image(systemName: entry.kind == "discussion" ? "bubble.left.and.bubble.right" : "link")
                        .foregroundStyle(Theme.accentText(scheme))
                      Text(entry.kind == "discussion" ? "\(entry.source) · 原讨论" : "\(entry.source) · 收录")
                        .foregroundStyle(.primary)
                      if let rc = entry.reply_count {
                        Text("\(rc) 回复").font(.caption).foregroundStyle(.secondary)
                      }
                      Spacer()
                      Image(systemName: "chevron.right").font(.caption).foregroundStyle(.secondary)
                    }
                    .padding(12)
                    .background(.primary.opacity(0.06), in: RoundedRectangle(cornerRadius: 12))
                  }
                  .accessibilityIdentifier("discussion-\(entry.source)")
                }
              }
            }
          }
          .padding(24)
          .padding(.bottom, 20)
          }
        } else if failed {
          VStack(spacing: 12) {
            Image(systemName: "wifi.exclamationmark").font(.largeTitle).foregroundStyle(.secondary)
            Text("暂无法加载正文").font(.headline)
            Text("未缓存或 \(failureReason)").font(.footnote).foregroundStyle(.secondary)
              .multilineTextAlignment(.center)
            Button("重试") { Task { await fetch() } }
              .buttonStyle(.borderedProminent)
              .tint(Theme.brandYellow)
              .foregroundStyle(.black)
              .accessibilityIdentifier("detail-retry")
          }
          .frame(maxWidth: .infinity)
          .padding(48)
          .padding(.top, 60)
        } else {
          ProgressView().padding(80)
        }
      }
      .ignoresSafeArea(edges: showCover ? .top : [])
      Button {
        dismiss()
      } label: {
        Image(systemName: "chevron.left").font(.headline).foregroundStyle(.primary)
          .frame(width: 44, height: 44)
          .background(.regularMaterial, in: Circle())
      }.accessibilityLabel("返回").padding(16)
    }
    .safeAreaInset(edge: .bottom) {
      if let post = story {
        let liked = store.isLiked(post)
        let saved = store.isSaved(post)
        VStack(spacing: 0) {
          StateErrorBar(store: store)
          Divider()
          HStack(spacing: 12) {
            Button {
              store.setLiked(post.id, value: !liked)
            } label: {
              Label(liked ? "已喜欢" : "喜欢", systemImage: liked ? "heart.fill" : "heart")
                .foregroundStyle(liked ? Color.red : Color.primary)
                .lineLimit(1)
                .minimumScaleFactor(0.75)
                .frame(minHeight: 44)
            }
            .accessibilityIdentifier("detail-like")

            Spacer(minLength: 4)

            if let replies = post.reply_count {
              if let dURL = isHTTP(post.discussion_url) {
                Button {
                  openInApp(dURL.absoluteString)
                } label: {
                  Label("\(replies) 条讨论", systemImage: "bubble.left")
                    .foregroundStyle(.secondary)
                    .lineLimit(1)
                    .minimumScaleFactor(0.75)
                    .frame(minHeight: 44)
                }
              } else {
                Label("\(replies) 条讨论", systemImage: "bubble.left")
                  .foregroundStyle(.secondary)
                  .font(.subheadline)
                  .lineLimit(1)
                  .minimumScaleFactor(0.75)
              }
            }

            Spacer(minLength: 4)

            Button {
              store.setSaved(post.id, value: !saved)
            } label: {
              Label(saved ? "已收藏" : "收藏文章", systemImage: saved ? "bookmark.fill" : "bookmark")
                .foregroundStyle(saved ? Color.orange : Color.primary)
                .lineLimit(1)
                .minimumScaleFactor(0.75)
                .frame(minHeight: 44)
            }
            .accessibilityIdentifier("detail-save")
          }
          .font(.subheadline.weight(.medium))
          .padding(.horizontal, 24)
          .padding(.vertical, 6)
        }
        .background(.regularMaterial)
      }
    }
    .offset(x: horizontalOffset)
    .shadow(color: .black.opacity(horizontalOffset > 0 ? 0.25 : 0), radius: 12, x: -4)
    .animation(
      swipeBack == .idle && dismissedOffset == nil
        ? .interactiveSpring(response: 0.25, dampingFraction: 0.85) : nil,
      value: horizontalOffset
    )
    .simultaneousGesture(swipeBackGesture)
    .navigationBarBackButtonHidden()
    .toolbar(.hidden, for: .navigationBar)
    .toolbar(.hidden, for: .tabBar)
    .sheet(item: $openedURL) { item in SafariSheet(url: item.url) }
    .task { await fetch() }
  }
}
