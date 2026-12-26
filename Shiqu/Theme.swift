import SwiftUI

enum Theme {
  static let brandYellow = Color(red: 1.0, green: 0.86, blue: 0.22)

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
}

struct BrandMark: View {
  let size: CGFloat
  var body: some View {
    Image("Mark").resizable().frame(width: size, height: size)
      .clipShape(RoundedRectangle(cornerRadius: size * 0.235, style: .continuous))
      .accessibilityHidden(true)
  }
}
