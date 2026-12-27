import SwiftUI

struct SavesView: View {
  let reader: Reader
  @ObservedObject var store: LibraryStore
  var scrollToTopToken: Int = 0
  @State private var items: [Post] = []
  @State private var totalSaved = 0
  @State private var selectedFolderID: Int?
  @State private var order = "newest"
  @State private var loading = false
  @State private var errorText = ""
  @State private var showCreateFolder = false
  @State private var newFolderName = ""
  @State private var showRenameFolder = false
  @State private var renameTarget: FolderItem?
  @State private var renameText = ""
  @State private var deleteTarget: FolderItem?
  @State private var pendingUnsaveBackup: (post: Post, index: Int, prevTotal: Int)?
  @Environment(\.colorScheme) private var scheme
  @Environment(\.dynamicTypeSize) private var dynamicTypeSize

  private var selectedFolderName: String {
    guard let id = selectedFolderID else { return "全部收藏" }
    return store.folders.first(where: { $0.id == id })?.name ?? "文件夹"
  }

  func reload() async {
    loading = true
    defer { loading = false }
    await store.loadFolders()
    if let fid = selectedFolderID, !store.folders.contains(where: { $0.id == fid }) {
      selectedFolderID = nil
    }
    var path = "/v1/saves?order=\(order)"
    if let fid = selectedFolderID { path += "&folder_id=\(fid)" }
    do {
      let resp: SavesResponse = try await reader.load(path)
      items = resp.items
      totalSaved = resp.total
      pendingUnsaveBackup = nil
      store.ingest(resp.items)
      errorText = ""
    } catch let err as ServiceFailure {
      errorText = err.detail
    } catch {
      errorText = "加载收藏失败，请下拉重试"
    }
  }

  func createFolder() async {
    let trimmed = newFolderName.trimmingCharacters(in: .whitespaces)
    guard !trimmed.isEmpty else { return }
    do {
      let body = try JSONEncoder().encode(["name": trimmed])
      let _: FolderItem = try await reader.load("/v1/folders", method: "POST", body: body)
      newFolderName = ""
      errorText = ""
      await reload()
    } catch let err as ServiceFailure {
      errorText = err.detail
    } catch {
      errorText = "新建文件夹失败"
    }
  }

  func renameFolder(_ target: FolderItem, to newName: String) async {
    let trimmed = newName.trimmingCharacters(in: .whitespaces)
    guard !trimmed.isEmpty else { return }
    do {
      let body = try JSONEncoder().encode(["name": trimmed])
      let _: FolderItem = try await reader.load(
        "/v1/folders/\(target.id)", method: "PATCH", body: body)
      renameTarget = nil
      renameText = ""
      errorText = ""
      await reload()
    } catch let err as ServiceFailure {
      errorText = err.detail
    } catch {
      errorText = "重命名失败"
    }
  }

  func deleteFolder(_ target: FolderItem) async {
    do {
      _ = try await reader.data("/v1/folders/\(target.id)", method: "DELETE")
      if selectedFolderID == target.id { selectedFolderID = nil }
      errorText = ""
      await reload()
    } catch let err as ServiceFailure {
      errorText = err.detail
    } catch {
      errorText = "移除文件夹失败"
    }
  }

  var body: some View {
    VStack(alignment: .leading, spacing: 0) {
      HStack {
        Text("收藏").font(.title.bold())
        Spacer()
        Button {
          newFolderName = ""
          showCreateFolder = true
        } label: {
          Image(systemName: "folder.badge.plus").frame(width: 44, height: 44)
        }
        .accessibilityLabel("新建文件夹")
        .accessibilityIdentifier("add-folder")
        NavigationLink {
          SearchView(reader: reader, store: store, scope: .saved)
        } label: {
          Image(systemName: "magnifyingglass").frame(width: 44, height: 44)
        }
        .accessibilityLabel("搜索收藏")
        .accessibilityIdentifier("saves-search")
      }
      .padding(.horizontal, 20)
      .padding(.vertical, 8)

      StateErrorBar(store: store)

      ScrollViewReader { proxy in
        ScrollView {
          VStack(alignment: .leading, spacing: 14) {
            Color.clear.frame(height: 0).id("saves-top")
            if !errorText.isEmpty {
            Text(errorText).font(.footnote).foregroundStyle(.red)
              .padding(.horizontal, 4)
          }

          if !store.folders.isEmpty {
            ScrollView(.horizontal, showsIndicators: false) {
              HStack(spacing: 10) {
                folderChip(id: nil, name: "全部收藏", count: totalSaved)
                ForEach(store.folders) { folder in
                  folderChip(id: folder.id, name: folder.name, count: folder.count, folder: folder)
                }
              }
              .padding(.horizontal, 2)
            }
          }

          VStack(alignment: .leading, spacing: 0) {
            HStack {
              Text(selectedFolderName).font(.headline)
              Text("\(items.count)").font(.caption).foregroundStyle(.secondary)
                .accessibilityIdentifier("saves-count")
              Spacer()
              Button {
                order = order == "newest" ? "oldest" : "newest"
                Task { await reload() }
              } label: {
                Label(
                  order == "newest" ? "最近收藏" : "最早收藏",
                  systemImage: "arrow.up.arrow.down"
                )
                .font(.caption.bold())
                .foregroundStyle(.secondary)
              }
              .accessibilityIdentifier("saves-sort")
            }
            .padding(.bottom, 10)

            if items.isEmpty && !loading {
              ContentUnavailableView(
                selectedFolderID == nil ? "还没有收藏" : "这个文件夹还是空的",
                systemImage: selectedFolderID == nil ? "bookmark" : "folder",
                description: Text(
                  selectedFolderID == nil ? "点帖子上的书签就能保存。" : "在收藏列表里点归类按钮即可移入。"
                )
              )
              .frame(maxWidth: .infinity)
              .padding(.vertical, 20)
            } else {
              ForEach(Array(items.enumerated()), id: \.element.id) { idx, post in
                if idx > 0 { Divider().padding(.vertical, 4) }
                savedRow(post)
              }
            }
          }
          .padding(16)
          .background(
            Color(uiColor: .secondarySystemGroupedBackground),
            in: RoundedRectangle(cornerRadius: 20)
          )
          }
          .padding(12)
        }
        .background(Color(uiColor: .systemGroupedBackground))
        .refreshable { await reload() }
        .onChange(of: scrollToTopToken) { _, _ in
          withAnimation(.easeOut(duration: 0.25)) {
            proxy.scrollTo("saves-top", anchor: .top)
          }
        }
      }
    }
    .toolbar(.hidden, for: .navigationBar)
    .task { await reload() }
    .onChange(of: store.saveVersion) { _, _ in
      Task { await reload() }
    }
    .onChange(of: store.saveRollbackVersion) { _, _ in
      if let backup = pendingUnsaveBackup {
        if !items.contains(where: { $0.id == backup.post.id }) {
          items.insert(backup.post, at: min(backup.index, items.count))
        }
        totalSaved = backup.prevTotal
        pendingUnsaveBackup = nil
      }
      Task { await reload() }
    }
    .alert("新建文件夹", isPresented: $showCreateFolder) {
      TextField("文件夹名称", text: $newFolderName)
      Button("取消", role: .cancel) {}
      Button("创建") { Task { await createFolder() } }
    }
    .alert("重命名文件夹", isPresented: $showRenameFolder) {
      TextField("新名称", text: $renameText)
      Button("取消", role: .cancel) { renameTarget = nil }
      Button("保存") {
        let target = renameTarget
        let name = renameText
        if let target {
          Task { await renameFolder(target, to: name) }
        }
      }
    }
    .confirmationDialog(
      "移除文件夹？",
      isPresented: Binding(
        get: { deleteTarget != nil },
        set: { if !$0 { deleteTarget = nil } }
      ),
      titleVisibility: .visible
    ) {
      if let target = deleteTarget {
        Button("移除「\(target.name)」", role: .destructive) {
          deleteTarget = nil
          Task { await deleteFolder(target) }
        }
      }
      Button("取消", role: .cancel) { deleteTarget = nil }
    } message: {
      Text("移除后该文件夹内的文章仍会保留在「全部收藏」。")
    }
  }

  private func folderChip(id: Int?, name: String, count: Int, folder: FolderItem? = nil) -> some View {
    let selected = selectedFolderID == id
    return HStack(spacing: 8) {
      Button {
        selectedFolderID = id
        Task { await reload() }
      } label: {
        VStack(alignment: .leading, spacing: 6) {
          HStack(spacing: 6) {
            Image(systemName: id == nil ? "bookmark.fill" : "folder.fill")
              .foregroundStyle(id == nil ? Color.orange : Theme.accentText(scheme))
            Text("\(count)").font(.caption).foregroundStyle(.secondary)
          }
          Text(name).font(.subheadline.bold()).foregroundStyle(.primary).lineLimit(1)
        }
      }
      .buttonStyle(.plain)
      .accessibilityIdentifier(id == nil ? "folder-all" : "folder-\(name)")

      if let folder {
        Menu {
          Button {
            renameTarget = folder
            renameText = folder.name
            showRenameFolder = true
          } label: {
            Label("重命名", systemImage: "pencil")
          }
          Button(role: .destructive) {
            deleteTarget = folder
          } label: {
            Label("移除文件夹", systemImage: "trash")
          }
        } label: {
          Image(systemName: "ellipsis.circle")
            .font(.subheadline)
            .foregroundStyle(.secondary)
            .frame(minWidth: 28, minHeight: 44)
        }
        .accessibilityLabel("管理 \(folder.name)")
        .accessibilityIdentifier("folder-menu-\(folder.name)")
      }
    }
    .padding(.horizontal, 14)
    .padding(.vertical, 10)
    .background(
      Color(uiColor: .secondarySystemGroupedBackground),
      in: RoundedRectangle(cornerRadius: 16)
    )
    .overlay {
      if selected {
        RoundedRectangle(cornerRadius: 16).stroke(Theme.brandYellow, lineWidth: 2)
      }
    }
  }

  private func savedRow(_ post: Post) -> some View {
    HStack(spacing: 12) {
      NavigationLink {
        Detail(reader: reader, store: store, id: post.id, scene: "saves")
      } label: {
        HStack(spacing: 12) {
          PostThumb(reader: reader, post: post)
          VStack(alignment: .leading, spacing: 5) {
            let display = store.displayTitle(for: post)
            TranslatedListTitle(
              text: display.text,
              isTranslated: display.isTranslated,
              lineLimit: dynamicTypeSize.isAccessibilitySize ? nil : 3
            )
            Text("\(post.source) · \(post.topic)")
              .font(.caption)
              .foregroundStyle(.secondary)
          }
          Spacer(minLength: 0)
        }
      }
      .buttonStyle(.plain)
      .accessibilityIdentifier("saved-post-\(post.id)")

      VStack(spacing: 6) {
        Menu {
          Button("移出文件夹") {
            Task {
              await store.setFolder(post.id, folderID: nil)
              await reload()
            }
          }
          ForEach(store.folders) { folder in
            Button {
              Task {
                await store.setFolder(post.id, folderID: folder.id)
                await reload()
              }
            } label: {
              HStack {
                Text(folder.name)
                if store.folderID(for: post) == folder.id {
                  Image(systemName: "checkmark")
                }
              }
            }
          }
        } label: {
          Image(systemName: "folder")
            .font(.subheadline)
            .foregroundStyle(.secondary)
            .frame(minWidth: 44, minHeight: 36)
        }
        .accessibilityLabel("归类")
        .accessibilityIdentifier("move-post-\(post.id)")

        Button {
          if let idx = items.firstIndex(where: { $0.id == post.id }) {
            pendingUnsaveBackup = (post: post, index: idx, prevTotal: totalSaved)
            items.remove(at: idx)
          }
          totalSaved = max(0, totalSaved - 1)
          store.setSaved(post.id, value: false)
        } label: {
          Image(systemName: "bookmark.fill")
            .font(.subheadline)
            .foregroundStyle(.orange)
            .frame(minWidth: 44, minHeight: 36)
        }
        .buttonStyle(.plain)
        .accessibilityLabel("取消收藏")
        .accessibilityIdentifier("unsave-post-\(post.id)")
      }
    }
    .padding(.vertical, 6)
  }
}
