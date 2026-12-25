import com.weightloss.betting.data.remote.*
import com.weightloss.betting.data.repository.*
import com.weightloss.betting.data.local.CacheManager
import com.weightloss.betting.ui.plan.*
import okhttp3.OkHttpClient
import retrofit2.Retrofit
import retrofit2.converter.gson.GsonConverterFactory
import java.util.UUID

fun await(check: () -> Boolean) {
    repeat(600) {
        if (check()) return
        Thread.sleep(10)
    }
    error("fixture timeout")
}

fun main(args:Array<String>) {
    val tokens = TokenManager("guest")
    val client = OkHttpClient.Builder()
        .addInterceptor(RetryInterceptor(tokens))
        .addInterceptor(AuthInterceptor(tokens) { AuthRepository() })
        .build()
    try {
        runCases(args[0], client, tokens)
    } finally {
        client.dispatcher.executorService.shutdown()
        client.connectionPool.evictAll()
    }
}

fun runCases(origin: String, client: OkHttpClient, tokens: TokenManager) {
    val warning = PlanDecision.ABANDON.warningFor(7.25)
    check(warning.contains("¥7.25") && warning.contains("¥14.50"))
    val api = Retrofit.Builder().baseUrl(origin+"/").client(client)
        .addConverterFactory(GsonConverterFactory.create()).build().create(ApiService::class.java)
    val cases = listOf(
        PlanDecision.EXIT to "已生效",PlanDecision.CANCEL to "已解冻",PlanDecision.EXIT to "已变化",
        PlanDecision.ABANDON to "已放弃",PlanDecision.EXIT to "仍待确认",PlanDecision.EXIT to "已变化",
        PlanDecision.ABANDON to "已变化",PlanDecision.EXIT to "已退出等待",PlanDecision.EXIT to "请返回计划列表",
        PlanDecision.DECLINE to "已拒绝", PlanDecision.REVOKE to "已撤销",
        PlanDecision.CONFIRM to "已生效", PlanDecision.EXIT to "重新登录",
        PlanDecision.EXIT to "请返回计划列表"
    )
    for ((index,entry) in cases.withIndex()) {
        val n = index+1
        val id = "p$n"
        tokens.owner = when(n) {2,11,12 -> "owner"; 6 -> "outsider"; else -> "guest"}
        val vm = PlanDetailViewModel(BettingPlanRepository(api,CacheManager()),tokens)
        vm.loadPlanDetail(id,true)
        await { vm.planDetailState.value is PlanDetailState.Success }
        if (n == 3) tokens.generation = UUID.randomUUID()
        vm.decide(id,entry.first)
        vm.decide(id,entry.first)
        await { vm.decisionState.value is DecisionState.Finished }
        val message = (vm.decisionState.value as DecisionState.Finished).message
        check(message.contains(entry.second)) { "case $n: $message" }
        if (n == 1) check(message.contains("未接受")) { message }
        if (n == 2 || n == 5) check(message.contains("未收到")) { message }
    }
    val list = PlanListViewModel(BettingPlanRepository(api, CacheManager()))
    list.loadPlans("guest", forceRefresh = true)
    list.loadPlans("guest", "active", forceRefresh = true)
    await { list.planListState.value is PlanListState.Success && client.dispatcher.runningCallsCount() == 0 }
    check((list.planListState.value as PlanListState.Success).plans.single().id == "current")
    println("PASS latest list filter retained after late refresh")
}
