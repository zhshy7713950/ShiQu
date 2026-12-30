import SwiftUI

struct SavesView: View {
  let reader: Reader
  @ObservedObject var store: LibraryStore
  var scrollToTopToken: Int = 0
  @State private var items: [Post] = []
  @State private var editor: Post?
  @State private var managing = false
  @State private var selected = Set<Int>()
  @State private var tagInput = ""
  @State private var status = ""
  @State private var keyword = ""
  @State private var filterTag = ""
  @State private var filterSource = ""
  @State private var days = 0
  @State private var confirmRemove = false
  @State private var working = false
  @State private var requestID = UUID()
  @State private var pendingChecks = 0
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
    let token = UUID()
    requestID = token
    loading = true
    defer { if token == requestID { loading = false } }
    await store.loadFolders()
    guard requestID == token else { return }
    if let fid = selectedFolderID, !store.folders.contains(where: { $0.id == fid }) {
      selectedFolderID = nil
    }
    var path = "/v1/saves?order=\(order)"
    if let fid = selectedFolderID { path += "&folder_id=\(fid)" }
    path += "&status=\(status)&q=\(store.encodeQuery(keyword))"
    path += "&source=\(store.encodeQuery(filterSource))&tag=\(store.encodeQuery(filterTag))"
    if days > 0 { path += "&since=\(Int(Date().timeIntervalSince1970) - days*86400)" }
    do {
      let resp: SavesResponse = try await reader.load(path)
      guard requestID == token else { return }
      items = resp.items
      selected.formIntersection(items.map(\.id))
      totalSaved = resp.total
      pendingUnsaveBackup = nil
      store.ingest(resp.items)
      errorText = ""
      if pendingChecks < 4 && items.contains(where: { $0.archive_status == "pending" }) {
        pendingChecks += 1
        Task {
          try? await Task.sleep(for: .seconds(3))
          if token == requestID && !managing { await reload() }
        }
      }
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
        Button(managing ? "完成" : "管理") {
          selected.removeAll()
          managing.toggle()
        }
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
      controls.padding(.horizontal, 16)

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
              Text(selectedFolderName).font(.headline).lineLimit(1)
              ExportMenu(reader: reader, title: managing ? "导出选中" : (selectedFolderID == nil ? "导出全部" : "导出文件夹"),
                ids: managing ? Array(selected) : nil, folder: managing ? nil : selectedFolderID)
                .font(.footnote).disabled(managing && selected.isEmpty)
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
    .disabled(working)
    .sheet(item: $editor, onDismiss: { Task { await reload() } }) { post in
      SaveEditor(reader: reader, post: post)
    }
    .confirmationDialog("取消选中的 \(selected.count) 篇收藏？", isPresented: $confirmRemove, titleVisibility: .visible) {
      Button("取消收藏", role: .destructive) { Task { await apply(["saved": false]) } }
    }
    .toolbar(.hidden, for: .navigationBar)
    .task { pendingChecks = 0; await reload() }
    .onDisappear { requestID = UUID() }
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

  private func apply(_ mutation: [String: Any]) async {
    guard !working else { return }
    working = true
    defer { working = false }
    var failures = Set<Int>()
    let targets = items.filter { selected.contains($0.id) }
    for post in targets {
      do {
        var values = mutation
        values["saved_version"] = post.saved_version
        let data = try JSONSerialization.data(withJSONObject: values)
        let result: StateUpdateResult = try await reader.load("/v1/posts/\(post.id)/state", method: "PUT", body: data)
        store.acceptSave(result)
      } catch { failures.insert(post.id) }
    }
    await reload()
    await store.loadStats()
    selected = failures.intersection(items.map(\.id))
    if !failures.isEmpty {
      errorText = "\(failures.count) 篇未完成，已保留仍可见的失败项，请核对文件夹后重试"
    }
  }

  @ViewBuilder private var controls: some View {
    DisclosureGroup("筛选收藏") {
      HStack {
        NavigationLink("归档容量") { ArchiveStorage(reader: reader) }
        Spacer()
        NavigationLink("回收站") { ArchiveTrash(reader: reader, store: store) }
      }.padding(.vertical, 6)
      Picker("归档状态", selection: $status) {
        Text("全部").tag("")
        ForEach(["complete", "partial", "link", "failed"], id: \.self) { key in
          Text(archiveLabels[key] ?? key).tag(key)
        }
      }
      TextField("正文、标题、备注或标签", text: $keyword)
      TextField("来源名称", text: $filterSource)
      TextField("标签", text: $filterTag)
      Picker("收藏时间", selection: $days) {
        ForEach([0, 7, 30, 90], id: \.self) { n in Text(n == 0 ? "不限" : "近\(n)天").tag(n) }
      }.pickerStyle(.segmented)
      HStack {
        Button("重置") {
          status = ""
          keyword = ""
          filterSource = ""
          filterTag = ""
          days = 0
          Task { await reload() }
        }
        Spacer()
        Button("应用筛选") { Task { await reload() } }
      }.padding(.vertical, 6)
    }.textFieldStyle(.roundedBorder)
    if managing {
      HStack {
        Button("全选本页") { selected = Set(items.map(\.id)) }
        Text("已选 \(selected.count) 篇")
        Spacer()
        Menu("移动") {
          Button("移出文件夹") { Task { await apply(["folder_id": NSNull()]) } }
          ForEach(store.folders) { f in
            Button(f.name) { Task { await apply(["folder_id": f.id]) } }
          }
        }.disabled(selected.isEmpty)
        Button("取消收藏", role: .destructive) { confirmRemove = true }.disabled(selected.isEmpty)
      }.font(.subheadline)
      HStack {
        TextField("批量标签，用逗号分隔", text: $tagInput).textFieldStyle(.roundedBorder)
        Button("追加标签") { Task { await apply(["add_tags": splitTags(tagInput)]) } }
          .disabled(selected.isEmpty || splitTags(tagInput).isEmpty)
      }
    }
  }

  private func savedRow(_ post: Post) -> some View {
    VStack(alignment: .leading) {
      if managing {
        Button {
          if !selected.insert(post.id).inserted { selected.remove(post.id) }
        } label: {
          Label(selected.contains(post.id) ? "已选" : "选择", systemImage: selected.contains(post.id) ? "checkmark.circle.fill" : "circle")
        }.accessibilityIdentifier("select-\(post.id)")
      }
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
      HStack {
        if let state = post.archive_status {
          NavigationLink(archiveLabels[state] ?? state) { ArchiveView(reader: reader, id: post.id) }
            .fontWeight(.medium)
            .padding(.horizontal, 8).padding(.vertical, 5)
            .background(Theme.brandYellow.opacity(0.18), in: RoundedRectangle(cornerRadius: 6))
        }
        ExportMenu(reader: reader, title: "导出", ids: [post.id])
        Button("标签与备注") { editor = post }.accessibilityIdentifier("organize-\(post.id)")
        Text((post.tags ?? []).joined(separator: " · ")).foregroundStyle(.secondary)
      }.font(.footnote)
      if let reason = post.archive_reason, ["partial","failed"].contains(post.archive_status ?? ""), !reason.isEmpty {
        Text(reason).foregroundStyle(.orange).font(.caption)
      }
      if let note = post.note, !note.isEmpty { Text(note).font(.subheadline) }
    }
    .padding(.vertical, 6)
  }
}

private func splitTags(_ input: String) -> [String] {
  input.components(separatedBy: CharacterSet(charactersIn: ",，"))
    .map { $0.trimmingCharacters(in: .whitespacesAndNewlines) }.filter { !$0.isEmpty }
}

private struct SaveEditor: View {
  let reader: Reader
  let post: Post
  @State private var tags = ""
  @State private var note = ""
  @State private var message = ""
  @Environment(\.dismiss) private var dismiss

  var body: some View {
    NavigationStack {
      Form {
        Section(post.title) {
          TextField("标签，用逗号分隔", text: $tags).accessibilityIdentifier("tags")
          TextField("备注", text: $note).accessibilityIdentifier("note")
        }
        if !message.isEmpty { Text(message).foregroundStyle(.red) }
      }
      .navigationTitle("标签与备注")
      .onAppear { tags = (post.tags ?? []).joined(separator: ", "); note = post.note ?? "" }
      .toolbar {
        ToolbarItem(placement: .cancellationAction) { Button("取消") { dismiss() } }
        ToolbarItem(placement: .confirmationAction) {
          Button("保存") {
            Task {
              do {
                let values: [String: Any] = ["tags": splitTags(tags), "note": note, "saved_version": post.saved_version ?? 0]
                _ = try await reader.data("/v1/posts/\(post.id)/state", method: "PUT", body: JSONSerialization.data(withJSONObject: values))
                dismiss()
              } catch { message = (error as? ServiceFailure)?.detail ?? "保存失败，请联网重试" }
            }
          }.accessibilityIdentifier("save-note")
        }
      }
    }
  }
}
