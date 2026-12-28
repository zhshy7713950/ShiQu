import SwiftUI

struct ReadingStats: View {
  private struct Summary: Decodable {
    let count: Int
    let saved, unfamiliar, active_ms: Int?
    let topics, previous, sources: [String: Int]
    let daily, calendar: [Int]
    let times: [Int]?
  }

  let reader: Reader
  @State private var days = 7
  @State private var data: Summary?
  @State private var failed = false

  var body: some View {
    List {
      HStack {
        ForEach([7, 30], id: \.self) { period in
          Button { days = period } label: {
            Text("近 \(period) 天").font(.subheadline.bold()).frame(maxWidth: .infinity)
              .padding(.vertical, 10)
              .foregroundStyle(days == period ? Color.black : Color.primary)
              .background(days == period ? Theme.brandYellow : Color.clear, in: Capsule())
              .contentShape(Rectangle())
          }.buttonStyle(.plain).accessibilityAddTraits(days == period ? .isSelected : [])
        }
      }.listRowBackground(Color.clear).listRowInsets(EdgeInsets())
      if let data {
        Section {
          LabeledContent("有效阅读", value: "\(data.count) 篇")
          metric("前台时长", duration(data.active_ms))
          metric("收藏率", percent(data.saved))
          LabeledContent("陌生主题比例", value: percent(data.unfamiliar))
        } footer: {
          Text("按北京时间统计，周期内同文只计一篇。陌生主题指上个周期未读过的主题。旧记录缺少时长时不估算。")
        }
        Section {
          trend("每日篇数", data.daily)
          if let times = data.times { trend("每日时长", times) }
        } header: { Text("近 \(days) 天趋势") }
        Section("兴趣分布 · 较前 \(days) 天") {
          if data.topics.isEmpty { Text("暂无数据") }
          ForEach(Set(data.topics.keys).union(data.previous.keys).sorted(), id: \.self) { name in
            let count = data.topics[name, default: 0]
            let delta = count - data.previous[name, default: 0]
            VStack(alignment: .leading) {
              LabeledContent(name, value: "\(count) 篇  " + (data.previous.isEmpty ? "" : String(format: "%+d", delta)))
              ProgressView(value: Double(count), total: Double(max(1, data.count))).tint(Theme.brandYellow)
            }
          }
        }
        Section("常读来源") {
          if data.sources.isEmpty { Text("暂无数据") }
          ForEach(data.sources.keys.sorted { data.sources[$0, default: 0] > data.sources[$1, default: 0] }.prefix(5), id: \.self) { name in
            LabeledContent(name, value: "\(data.sources[name, default: 0]) 篇")
          }
        }
        Section {
          calendar(data.calendar)
        } header: { Text("年度活跃日历") }
      } else if failed {
        Button("读取失败，重新加载") { Task { await load() } }
      } else { ProgressView() }
    }
    .navigationTitle("阅读统计")
    .task(id: days) { await load() }
  }

  private func load() async {
    data = nil
    failed = false
    do {
      let result: Summary = try await reader.load("/v1/reading-stats?days=\(days)")
      if !Task.isCancelled { data = result }
    } catch { if !Task.isCancelled { failed = true } }
  }

  private func metric(_ title: String, _ value: String) -> some View {
    HStack {
      Text(title)
      Spacer()
      Text(value).foregroundStyle(.secondary)
    }.accessibilityElement(children: .contain)
  }

  private func percent(_ value: Int?) -> String {
    value.map { "\($0)%" } ?? "暂无数据"
  }

  private func duration(_ value: Int?) -> String {
    guard let value else { return "暂无数据" }
    return value >= 60000 ? "\(value / 60000) 分钟" : "\(value / 1000) 秒"
  }

  private func trend(_ title: String, _ values: [Int]) -> some View {
    VStack(alignment: .leading) {
      Text(title).font(.subheadline)
      let peak = max(values.max() ?? 0, 1)
      GeometryReader { proxy in
        HStack(alignment: .bottom, spacing: 3) {
          ForEach(values.indices, id: \.self) { i in
            let value = values[i]
            RoundedRectangle(cornerRadius: 3)
              .fill(value == 0 ? Color.secondary.opacity(0.2) : Theme.brandYellow)
              .frame(height: max(2, proxy.size.height * CGFloat(value) / CGFloat(peak)))
              .accessibilityLabel(i == values.count - 1 ? "今天" : "\(values.count - i - 1) 天前")
              .accessibilityValue(title == "每日篇数" ? "\(value) 篇" : duration(value))
          }
        }.frame(maxHeight: .infinity, alignment: .bottom)
      }.frame(height: 48)
      HStack { Text("\(days - 1) 天前"); Spacer(); Text("今天") }.font(.caption).foregroundStyle(.secondary)
    }.padding(.vertical, 4)
  }

  private func calendar(_ values: [Int]) -> some View {
    VStack(alignment: .leading, spacing: 12) {
      Text("近一年有 \(values.filter { $0 > 0 }.count) 天阅读")
      Canvas { context, size in
        let step = size.width / 53
        for (index, count) in values.enumerated() {
          let cell = CGRect(x: CGFloat(index / 7) * step, y: CGFloat(index % 7) * step,
                            width: step - 1, height: step - 1)
          let color = count == 0 ? Color.secondary.opacity(0.14) : Theme.brandYellow.opacity(min(1, 0.4 + Double(count) / 10))
          context.fill(Path(roundedRect: cell, cornerRadius: 1), with: .color(color))
        }
      }.aspectRatio(53.0 / 7, contentMode: .fit)
      Text("从左到右，每列 7 天，颜色越深阅读越多。").font(.caption).foregroundStyle(.secondary)
    }.padding(.vertical, 6)
  }
}
