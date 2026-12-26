import SwiftUI

enum Theme {
  static let brandYellow = Color(red: 1.0, green: 0.867, blue: 0.224) // #ffdd39

  static let statusHealthy = Color(red: 0.125, green: 0.502, blue: 0.365) // #20805d
  static let statusWarning = Color(red: 0.867, green: 0.506, blue: 0.169) // #dd812b
  static let statusDanger = Color(red: 0.80, green: 0.22, blue: 0.20)

  static let pageBackground = Color(uiColor: .systemGroupedBackground)
  static let cardSurface = Color(uiColor: .secondarySystemGroupedBackground)

  static func accentText(_ scheme: ColorScheme) -> Color {
    scheme == .dark
      ? Color(red: 0.96, green: 0.75, blue: 0.38)
      : Color(red: 0.56, green: 0.33, blue: 0.11)
  }

  static func tagForeground(_ scheme: ColorScheme) -> Color {
    scheme == .dark
      ? Color(red: 1.0, green: 0.87, blue: 0.42)
      : Color(red: 0.49, green: 0.33, blue: 0.05)
  }

  static func tagBackground(_ scheme: ColorScheme) -> Color {
    scheme == .dark
      ? Color(red: 0.98, green: 0.80, blue: 0.20).opacity(0.22)
      : Color.yellow.opacity(0.22)
  }

  static func readerPaper(_ scheme: ColorScheme) -> Color {
    scheme == .dark
      ? Color(red: 0.08, green: 0.08, blue: 0.09)
      : Color(red: 0.98, green: 0.97, blue: 0.94)
  }

  static func readerQuickCard(_ scheme: ColorScheme) -> Color {
    scheme == .dark
      ? Color(red: 0.13, green: 0.13, blue: 0.14)
      : Color(red: 1.0, green: 0.992, blue: 0.973) // #fffdf8
  }

  static func readerDivider(_ scheme: ColorScheme) -> Color {
    scheme == .dark
      ? Color.white.opacity(0.14)
      : Color(red: 0.863, green: 0.847, blue: 0.808) // #dcd8ce
  }

  static func readerOriginalText(_ scheme: ColorScheme) -> Color {
    scheme == .dark
      ? Color(red: 0.66, green: 0.65, blue: 0.60)
      : Color(red: 0.412, green: 0.412, blue: 0.376) // #696960
  }

  static func readerCodeBackground(_ scheme: ColorScheme) -> Color {
    scheme == .dark
      ? Color.white.opacity(0.07)
      : Color(red: 0.945, green: 0.929, blue: 0.886) // #f1ede2
  }

  static func aiTrayBackground(_ scheme: ColorScheme) -> Color {
    scheme == .dark
      ? Color(red: 0.25, green: 0.20, blue: 0.05)
      : brandYellow
  }

  static func aiTrayPrimary(_ scheme: ColorScheme) -> Color {
    scheme == .dark
      ? Color(red: 1.0, green: 0.96, blue: 0.80)
      : Color(red: 0.106, green: 0.11, blue: 0.118) // #1b1c1e
  }

  static func aiTraySecondary(_ scheme: ColorScheme) -> Color {
    scheme == .dark
      ? Color(red: 0.847, green: 0.776, blue: 0.51)
      : Color(red: 0.318, green: 0.263, blue: 0.09) // #514317
  }

  static func inkPrimary(_ scheme: ColorScheme) -> Color {
    scheme == .dark
      ? brandYellow
      : Color(red: 0.125, green: 0.129, blue: 0.141) // #202124
  }

  static func inkPrimaryText(_ scheme: ColorScheme) -> Color {
    scheme == .dark
      ? Color(red: 0.106, green: 0.11, blue: 0.118)
      : .white
  }

  static func noteBackground(_ scheme: ColorScheme) -> Color {
    scheme == .dark
      ? Color(red: 0.09, green: 0.22, blue: 0.18)
      : Color(red: 0.871, green: 0.953, blue: 0.929) // #def3ed
  }

  static func noteForeground(_ scheme: ColorScheme) -> Color {
    scheme == .dark
      ? Color(red: 0.663, green: 0.91, blue: 0.835)
      : Color(red: 0.086, green: 0.322, blue: 0.239) // #16523d
  }

  static func bannerBackground(_ scheme: ColorScheme) -> Color {
    scheme == .dark
      ? Color(red: 0.10, green: 0.21, blue: 0.29)
      : Color(red: 0.80, green: 0.92, blue: 0.98)
  }

  static func bannerForeground(_ scheme: ColorScheme) -> Color {
    scheme == .dark
      ? Color(red: 0.89, green: 0.95, blue: 1.0)
      : Color(red: 0.06, green: 0.18, blue: 0.29)
  }

  static func accountCardBackground(_ scheme: ColorScheme) -> Color {
    scheme == .dark
      ? Color.yellow.opacity(0.16)
      : Color.yellow.opacity(0.30)
  }

  static func eventBackground(_ scheme: ColorScheme) -> Color {
    scheme == .dark
      ? Color(red: 0.12, green: 0.21, blue: 0.28)
      : Color(red: 0.914, green: 0.957, blue: 0.980) // #e9f4fa
  }

  static func eventForeground(_ scheme: ColorScheme) -> Color {
    scheme == .dark
      ? Color(red: 0.72, green: 0.87, blue: 0.96)
      : Color(red: 0.141, green: 0.314, blue: 0.416) // #24506a
  }

  static let ribbonInk = Color(red: 0.09, green: 0.094, blue: 0.098) // #171819
  static let heroGradientBottom = Color(red: 0.012, green: 0.145, blue: 0.165) // #03252a

  static func editionNumber(_ scheme: ColorScheme) -> Color {
    scheme == .dark
      ? Color(red: 0.96, green: 0.78, blue: 0.30)
      : Color(red: 0.502, green: 0.376, blue: 0.031) // #806008
  }

  static func reasonHighlight(_ scheme: ColorScheme) -> Color {
    scheme == .dark
      ? brandYellow.opacity(0.42)
      : brandYellow.opacity(0.65)
  }
}

struct ShiquCard<Content: View>: View {
  var padding: CGFloat = 16
  @ViewBuilder let content: () -> Content

  var body: some View {
    VStack(alignment: .leading, spacing: 0) {
      content()
    }
    .padding(padding)
    .frame(maxWidth: .infinity, alignment: .leading)
    .background(Theme.cardSurface, in: RoundedRectangle(cornerRadius: 18, style: .continuous))
  }
}

struct StatusDot: View {
  let color: Color
  var size: CGFloat = 9

  var body: some View {
    Circle()
      .fill(color)
      .frame(width: size, height: size)
  }
}

struct ShiquSectionHeader: View {
  let title: String

  init(_ title: String) {
    self.title = title
  }

  var body: some View {
    Text(title)
      .font(.headline.weight(.bold))
      .foregroundStyle(.primary)
      .padding(.horizontal, 4)
      .padding(.top, 6)
  }
}

@MainActor
final class AppIconSelection: ObservableObject {
  static let shared = AppIconSelection()
  @Published private(set) var current = UIApplication.shared.alternateIconName

  func refresh() {
    current = UIApplication.shared.alternateIconName
  }
}

struct BrandMark: View {
  @ObservedObject private var icon = AppIconSelection.shared
  let size: CGFloat
  var body: some View {
    Image("Mark" + (icon.current ?? "")).resizable().frame(width: size, height: size)
      .clipShape(RoundedRectangle(cornerRadius: size * 0.235, style: .continuous))
      .accessibilityHidden(true)
  }
}
