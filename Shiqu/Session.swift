import Security
import SwiftUI

private enum Vault {
  static func key(_ server: String) -> [String: Any] {
    [
      kSecClass as String: kSecClassGenericPassword,
      kSecAttrService as String: "local.shiyue.Shiqu.session",
      kSecAttrAccount as String: server,
    ]
  }

  static func read(_ server: String) -> String? {
    var query = key(server)
    query[kSecReturnData as String] = true
    var result: CFTypeRef?
    guard SecItemCopyMatching(query as CFDictionary, &result) == errSecSuccess,
      let data = result as? Data
    else { return nil }
    return String(data: data, encoding: .utf8)
  }

  static func save(_ token: String?, server: String) throws {
    var query = key(server)
    let status = SecItemDelete(query as CFDictionary)
    guard status == errSecSuccess || status == errSecItemNotFound else {
      throw URLError(.noPermissionsToReadFile)
    }
    if let token {
      query[kSecAttrAccessible as String] = kSecAttrAccessibleWhenUnlockedThisDeviceOnly
      query[kSecValueData as String] = Data(token.utf8)
      guard SecItemAdd(query as CFDictionary, nil) == errSecSuccess else {
        throw URLError(.cannotCreateFile)
      }
    }
  }
}

private final class NoRedirects: NSObject, URLSessionTaskDelegate {
  func urlSession(
    _ session: URLSession, task: URLSessionTask,
    willPerformHTTPRedirection response: HTTPURLResponse,
    newRequest request: URLRequest, completionHandler: @escaping (URLRequest?) -> Void
  ) {
    completionHandler(nil)
  }
}

struct ServiceFailure: Error, Decodable { let detail: String }

struct Reader {
  let base: URL
  let token: String?
  var expired: @MainActor () -> Void = {}
  static let network = URLSession(
    configuration: .ephemeral, delegate: NoRedirects(), delegateQueue: nil)

  func request(_ path: String, method: String, body: Data?) throws -> URLRequest {
    guard let url = URL(string: path, relativeTo: base)?.absoluteURL, url.host == base.host,
      url.port == base.port, url.scheme == base.scheme, path.hasPrefix("/v1/")
    else { throw URLError(.badURL) }
    // A refresh waits for NAS collection. Ordinary reads keep the short deadline.
    let archiveUpdate = method == "POST" && path.hasPrefix("/v1/archives/")
    let timeout: TimeInterval = path.hasPrefix("/v1/backups") || path == "/v1/exports" ? 1800 : path == "/v1/refresh" ? 300 : (path.hasSuffix("/refresh") || archiveUpdate ? 90 : 20)
    var request = URLRequest(
      url: url, cachePolicy: .reloadIgnoringLocalCacheData, timeoutInterval: timeout)
    request.httpMethod = method
    request.httpBody = body
    if body != nil { request.setValue("application/json", forHTTPHeaderField: "Content-Type") }
    if let token { request.setValue("Bearer " + token, forHTTPHeaderField: "Authorization") }
    return request
  }

  func data(_ path: String, method: String = "GET", body: Data? = nil) async throws -> Data {
    let (data, response) = try await Self.network.data(for: request(path, method: method, body: body))
    try await validate(response, data: data)
    return data
  }

  func validate(_ response: URLResponse, data: Data) async throws {
    let status = (response as? HTTPURLResponse)?.statusCode
    if status == 401 {
      await expired()
      throw URLError(.userAuthenticationRequired)
    }
    guard status == 200 else {
      if let failure = try? JSONDecoder().decode(ServiceFailure.self, from: data) { throw failure }
      throw URLError(.badServerResponse)
    }
  }

  func load<T: Decodable>(_ path: String, method: String = "GET", body: Data? = nil) async throws
    -> T
  {
    try JSONDecoder().decode(T.self, from: await data(path, method: method, body: body))
  }
}

@MainActor
final class Session: ObservableObject {
  @Published var reader: Reader?
  @Published var message = ""
  @Published var address: String
  private let key: String

  init() {
    var fallback = ""
    var pref = "server"
    #if DEBUG && targetEnvironment(simulator)
      if ProcessInfo.processInfo.environment["SHIQU_CLEAR_CACHE"] == "1" {
        FeedCache.clearAll()
      }
      if ProcessInfo.processInfo.environment["SHIQU_UI"] == "1" {
        fallback = "http://127.0.0.1:8766"
        pref = "testServer"
      } else {
        fallback = "http://127.0.0.1:8765"
      }
    #endif
    key = pref
    address = UserDefaults.standard.string(forKey: pref) ?? fallback
    if let base = Self.endpoint(address), let token = Vault.read(base.absoluteString) {
      activate(base, token)
    }
  }

  static func describeNetworkError(_ error: Error) -> String {
    if let failure = error as? ServiceFailure {
      return failure.detail
    }
    if let urlError = error as? URLError {
      switch urlError.code {
      case .userAuthenticationRequired:
        return "账号或密码错误"
      case .notConnectedToInternet, .dataNotAllowed:
        return "当前无网络连接"
      case .cannotFindHost, .dnsLookupFailed:
        return "无法解析服务地址，请检查私人组网"
      case .cannotConnectToHost, .networkConnectionLost, .timedOut:
        return "NAS 暂不可达，请检查家庭网络或组网"
      case .serverCertificateUntrusted, .serverCertificateHasBadDate,
        .serverCertificateNotYetValid, .serverCertificateHasUnknownRoot,
        .secureConnectionFailed:
        return "HTTPS 证书校验失败"
      default:
        return "连接失败，请检查地址和服务"
      }
    }
    return "NAS 暂不可达"
  }

  static func endpoint(_ address: String) -> URL? {
    guard let url = URL(string: address), url.host != nil, url.user == nil, url.password == nil,
      url.query == nil, url.fragment == nil, url.path.isEmpty || url.path == "/"
    else { return nil }
    if url.scheme == "https" { return url }
    #if DEBUG && targetEnvironment(simulator)
      if url.scheme == "http", url.host == "127.0.0.1" { return url }
    #endif
    return nil
  }

  func activate(_ base: URL, _ token: String) {
    reader = Reader(base: base, token: token) { [weak self] in
      if self?.reader?.token == token { self?.clear("会话已失效，请重新登录") }
    }
  }

  func clear(_ reason: String) {
    FeedCache.clearAll()
    guard let base = reader?.base else { return }
    reader = nil
    message = reason
    do { try Vault.save(nil, server: base.absoluteString) } catch {
      UserDefaults.standard.removeObject(forKey: key)
      message = "设备凭据清理失败，请从其他会话撤销"
    }
  }

  func login(name: String, password: String) async {
    struct Result: Decodable { let token: String }
    guard let base = Self.endpoint(address) else {
      message = "请填写有效的 HTTPS 服务地址"
      return
    }
    do {
      let payload = try JSONEncoder().encode([
        "name": name, "password": password, "device": UIDevice.current.model,
      ])
      let result: Result = try await Reader(base: base, token: nil).load(
        "/v1/login", method: "POST", body: payload)
      FeedCache.clearAll()
      try Vault.save(result.token, server: base.absoluteString)
      UserDefaults.standard.set(base.absoluteString, forKey: key)
      message = ""
      activate(base, result.token)
    } catch {
      message = Self.describeNetworkError(error)
    }
  }

  func logout() async {
    let old = reader
    clear("")
    do { _ = try await old?.data("/v1/sessions/current", method: "DELETE") } catch {
      if reader == nil { message = "已退出本机，服务端撤销未确认" }
    }
  }
}
