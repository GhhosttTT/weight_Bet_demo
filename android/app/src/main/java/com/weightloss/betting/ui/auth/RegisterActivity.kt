package com.weightloss.betting.ui.auth

import android.content.Intent
import android.os.Bundle
import android.view.View
import android.widget.ArrayAdapter
import android.widget.Toast
import androidx.activity.viewModels
import com.weightloss.betting.R
import com.weightloss.betting.databinding.ActivityRegisterBinding
import com.weightloss.betting.ui.base.BaseActivity
import com.weightloss.betting.ui.plan.CreatePlanActivity
import com.weightloss.betting.util.GenderMapper
import dagger.hilt.android.AndroidEntryPoint
import java.util.UUID

/**
 * 注册界面
 */
@AndroidEntryPoint
class RegisterActivity : BaseActivity() {
    
    private lateinit var binding: ActivityRegisterBinding
    private val viewModel: RegisterViewModel by viewModels()
    private val referralCode: String?
        get() = (intent?.data?.getQueryParameter("ref")
            ?: intent?.getStringExtra("growth_referral_code"))?.takeIf { it.isNotBlank() }
    private val growthSource: String?
        get() = (intent?.data?.getQueryParameter("utm_source")
            ?: intent?.getStringExtra("growth_source")
            ?: "android_register").takeIf { !it.isNullOrBlank() }
    private val growthCampaign: String?
        get() = (intent?.data?.getQueryParameter("utm_campaign")
            ?: intent?.getStringExtra("growth_campaign"))?.takeIf { it.isNotBlank() }
    private val handoffCode: String?
        get() = intent?.data?.getQueryParameter("handoff")?.takeIf { it.isNotBlank() }
    
    override fun onCreate(savedInstanceState: Bundle?) {
        super.onCreate(savedInstanceState)
        binding = ActivityRegisterBinding.inflate(layoutInflater)
        setContentView(binding.root)

        handoffCode?.let(viewModel::redeemHandoff)

        referralCode?.let { code ->
            val anonymousId = getPreferences(MODE_PRIVATE).getString("growth_anonymous_id", null)
                ?: UUID.randomUUID().toString().also { getPreferences(MODE_PRIVATE).edit().putString("growth_anonymous_id", it).apply() }
            viewModel.recordRegisterStarted(code, anonymousId, growthSource ?: "android_register", growthCampaign)
        }
        
        if (handoffCode != null || viewModel.handoffState.value != null) {
            showHandoff()
        } else {
            setupViews()
            observeViewModel()
        }
    }
    
    private fun setupViews() {
        // 设置性别下拉框 - 显示中文选项
        val genderAdapter = ArrayAdapter(this, android.R.layout.simple_spinner_item, GenderMapper.displayOptions)
        genderAdapter.setDropDownViewResource(android.R.layout.simple_spinner_dropdown_item)
        binding.spinnerGender.adapter = genderAdapter
        
        // 注册按钮
        binding.btnRegister.setOnClickListener {
            val email = binding.etEmail.text.toString()
            val password = binding.etPassword.text.toString()
            val confirmPassword = binding.etConfirmPassword.text.toString()
            val nickname = binding.etNickname.text.toString()
            val genderDisplay = binding.spinnerGender.selectedItem.toString()
            val gender = GenderMapper.toValue(genderDisplay)
            val age = binding.etAge.text.toString().toIntOrNull() ?: 0
            val height = binding.etHeight.text.toString().toDoubleOrNull() ?: 0.0
            val currentWeight = binding.etCurrentWeight.text.toString().toDoubleOrNull() ?: 0.0
            
            viewModel.register(
                email, password, confirmPassword, nickname, gender, age, height, currentWeight, referralCode, growthSource, growthCampaign
            )
        }
        
        binding.tvLogin.setOnClickListener { openLogin() }
    }

    private fun showHandoff() {
        binding.registrationFields.visibility = View.GONE
        binding.tvTitle.setText(R.string.handoff_title)
        binding.handoffPanel.visibility = View.VISIBLE
        binding.handoffLogin.setOnClickListener { openLogin() }

        viewModel.handoffState.observe(this) { state ->
            when (state) {
                HandoffState.Loading -> {
                    binding.handoffMessage.setText(R.string.handoff_loading)
                    binding.handoffLogin.visibility = View.GONE
                }
                HandoffState.Expired, HandoffState.Unavailable -> {
                    binding.handoffMessage.setText(
                        if (state == HandoffState.Expired) R.string.handoff_expired
                        else R.string.handoff_unavailable
                    )
                    binding.handoffLogin.visibility = View.VISIBLE
                }
                HandoffState.Success -> navigateToMain()
            }
        }
    }

    private fun openLogin() {
        startActivity(Intent(this, LoginActivity::class.java).apply {
            referralCode?.let { putExtra("growth_referral_code", it) }
            growthSource?.let { putExtra("growth_source", it) }
            growthCampaign?.let { putExtra("growth_campaign", it) }
        })
        finish()
    }

    private fun observeViewModel() {
        // 观察注册状态
        viewModel.registerState.observe(this) { state ->
            when (state) {
                is RegisterState.Loading -> {
                    showLoading(true)
                }
                is RegisterState.Success -> {
                    showLoading(false)
                    Toast.makeText(this, "注册成功", Toast.LENGTH_SHORT).show()
                    navigateToMain()
                }
                is RegisterState.Error -> {
                    showLoading(false)
                    Toast.makeText(this, state.message, Toast.LENGTH_LONG).show()
                }
            }
        }
    }
    
    private fun showLoading(show: Boolean) {
        binding.progressBar.visibility = if (show) View.VISIBLE else View.GONE
        binding.btnRegister.isEnabled = !show
    }
    
    private fun navigateToMain() {
        // 注册来自成果页时，直接承接用户刚刚产生的行动意愿。
        val intent = Intent(this, CreatePlanActivity::class.java)
        intent.flags = Intent.FLAG_ACTIVITY_NEW_TASK or Intent.FLAG_ACTIVITY_CLEAR_TASK
        startActivity(intent)
        finish()
    }
}
