import XCTest
@testable import WeightLossBetting

class APIServiceErrorTests: XCTestCase {
    
    var apiService: APIService!
    
    override func setUpWithError() throws {
        try super.setUpWithError()
        apiService = APIService.shared
    }
    
    override func tearDownWithError() throws {
        apiService = nil
        try super.tearDownWithError()
    }
    
    // MARK: - 认证接口错误测试
    
    func testLoginWithInvalidCredentials() async throws {
        let expectation = self.expectation(description: "Login should fail with invalid credentials")
        
        apiService.login(email: "invalid@example.com", password: "wrongpassword") { result in
            switch result {
            case .success:
                XCTFail("Login should not succeed with invalid credentials")
            case .failure(let error):
                print("✅ Login error test passed: \(error.localizedDescription)")
                expectation.fulfill()
            }
        }
        
        try await fulfillment(of: [expectation], timeout: 10)
    }
    
    func testLoginWithInvalidEmailFormat() throws {
        let expectation = self.expectation(description: "Login should fail with invalid email format")
        
        apiService.login(email: "invalid-email", password: "password123") { result in
            switch result {
            case .success:
                XCTFail("Login should not succeed with invalid email format")
            case .failure(let error):
                print("✅ Invalid email format test passed: \(error.localizedDescription)")
                expectation.fulfill()
            }
        }
        
        try wait(for: [expectation], timeout: 10)
    }
    
    func testRegisterWithWeakPassword() throws {
        let expectation = self.expectation(description: "Register should fail with weak password")
        
        apiService.register(email: "test@example.com", password: "123", nickname: "TestUser", gender: .male, age: 30, height: 170, currentWeight: 80) { result in
            switch result {
            case .success:
                XCTFail("Register should not succeed with weak password")
            case .failure(let error):
                print("✅ Weak password test passed: \(error.localizedDescription)")
                expectation.fulfill()
            }
        }
        
        try wait(for: [expectation], timeout: 10)
    }
    
    func testRegisterWithExistingEmail() throws {
        let expectation = self.expectation(description: "Register should fail with existing email")
        
        // Use the test account that should already exist
        apiService.register(email: "test1@qq.com", password: "newpassword123", nickname: "NewUser", gender: .male, age: 30, height: 170, currentWeight: 80) { result in
            switch result {
            case .success:
                XCTFail("Register should not succeed with existing email")
            case .failure(let error):
                print("✅ Existing email test passed: \(error.localizedDescription)")
                expectation.fulfill()
            }
        }
        
        try wait(for: [expectation], timeout: 10)
    }
    
    // MARK: - 用户接口错误测试
    
    func testGetUserProfileWithInvalidUserId() throws {
        let expectation = self.expectation(description: "Get user profile should fail with invalid ID")
        
        apiService.getUserProfile(userId: "invalid-user-id") { result in
            switch result {
            case .success:
                XCTFail("Get user profile should not succeed with invalid ID")
            case .failure(let error):
                print("✅ Invalid user ID test passed: \(error.localizedDescription)")
                expectation.fulfill()
            }
        }
        
        try wait(for: [expectation], timeout: 10)
    }
    
    // MARK: - 对赌计划接口错误测试
    
    func testGetBettingPlanWithInvalidId() throws {
        let expectation = self.expectation(description: "Get betting plan should fail with invalid ID")
        
        apiService.getBettingPlan(planId: "invalid-plan-id") { result in
            switch result {
            case .success:
                XCTFail("Get betting plan should not succeed with invalid ID")
            case .failure(let error):
                print("✅ Invalid plan ID test passed: \(error.localizedDescription)")
                expectation.fulfill()
            }
        }
        
        try wait(for: [expectation], timeout: 10)
    }
    
    // MARK: - 支付接口错误测试
    
    func testGetBalanceWithInvalidUserId() throws {
        let expectation = self.expectation(description: "Get balance should fail with invalid user ID")
        
        apiService.getBalance(userId: "invalid-user-id") { result in
            switch result {
            case .success:
                XCTFail("Get balance should not succeed with invalid user ID")
            case .failure(let error):
                print("✅ Invalid user ID for balance test passed: \(error.localizedDescription)")
                expectation.fulfill()
            }
        }
        
        try wait(for: [expectation], timeout: 10)
    }
    
    // MARK: - 网络错误测试
    
    func testNetworkTimeout() throws {
        throw XCTSkip("需要可注入的网络客户端或本地 stub 后才能验证超时行为")
    }
    
    func testServerUnavailable() throws {
        throw XCTSkip("需要可注入的网络客户端或专用不可用服务地址才能验证")
    }
}
